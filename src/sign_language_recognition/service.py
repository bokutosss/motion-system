from collections import Counter, deque
from pathlib import Path
from threading import RLock

import cv2
import numpy as np

from .constants import FSL_ALPHABET, SEQUENCE_LENGTH
from .dataset import label_counts, load_dataset, save_example
from .features import encode_sequence, extract_frame_features
from .model import load_model, train_model
from .transcription import WordTranscriber


MIN_SAMPLES_PER_LETTER = 2


class RecognitionService:
    def __init__(self, mp, classifier, joblib, classifier_type,
                 data_path, model_path, min_confidence):
        self.mp = mp
        self.classifier = classifier
        self.joblib = joblib
        self.classifier_type = classifier_type
        self.data_path = data_path
        self.model_path = model_path
        self.min_confidence = min_confidence
        self.hands = mp.solutions.hands.Hands(
            static_image_mode=False,
            max_num_hands=1,
            min_detection_confidence=0.6,
            min_tracking_confidence=0.5,
        )
        self.lock = RLock()
        self.sequence = deque(maxlen=SEQUENCE_LENGTH)
        self.predictions = deque(maxlen=7)
        self.transcriber = WordTranscriber()
        self.collection = None
        self.current_letter = None
        self.confidence = 0.0
        self.message = "Start the camera to begin"
        self.sample_counts = self._read_sample_counts()

    def _read_sample_counts(self):
        if not Path(self.data_path).exists():
            return Counter()
        _, labels = load_dataset(self.data_path)
        return label_counts(labels)

    def status(self):
        with self.lock:
            samples = {
                letter: int(self.sample_counts.get(letter, 0))
                for letter in FSL_ALPHABET
            }
            trained_samples = sum(
                min(count, MIN_SAMPLES_PER_LETTER)
                for count in samples.values()
            )
            return {
                "model_ready": self.classifier is not None,
                "samples": samples,
                "total_samples": sum(samples.values()),
                "trained_samples": trained_samples,
                "required_samples": len(FSL_ALPHABET) * MIN_SAMPLES_PER_LETTER,
                "minimum_per_letter": MIN_SAMPLES_PER_LETTER,
                "ready_to_train": all(
                    samples[letter] >= MIN_SAMPLES_PER_LETTER
                    for letter in FSL_ALPHABET
                ),
                "model_name": Path(self.model_path).name,
            }

    def start_collection(self, letter):
        if not isinstance(letter, str):
            raise ValueError("Choose a letter from A to Z.")
        letter = letter.strip().upper()
        if letter not in FSL_ALPHABET:
            raise ValueError("Choose a letter from A to Z.")
        with self.lock:
            if self.collection is not None:
                raise ValueError("Finish or cancel the current recording first.")
            self.collection = {
                "letter": letter,
                "frames": [],
                "missed_frames": 0,
            }
            self.message = f"Recording letter {letter}"
            return self._collection_status()

    def cancel_collection(self):
        with self.lock:
            self.collection = None
            self.message = "Recording cancelled"
            return self._collection_status()

    def action(self, action):
        if not isinstance(action, str):
            raise ValueError("Unknown text action.")
        actions = {
            "space": self.transcriber.commit_word,
            "backspace": self.transcriber.backspace,
            "clear": self.transcriber.clear,
        }
        if action not in actions:
            raise ValueError("Unknown text action.")
        with self.lock:
            actions[action]()
            return self._recognition_result(False)

    def process_jpeg(self, jpeg_data):
        if not jpeg_data:
            raise ValueError("No camera frame was received.")
        encoded = np.frombuffer(jpeg_data, dtype=np.uint8)
        frame = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
        if frame is None:
            raise ValueError("The uploaded frame is not a valid JPEG image.")
        with self.lock:
            return self._process_frame(frame)

    def _process_frame(self, frame):
        frame = cv2.flip(frame, 1)
        result = self.hands.process(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        found_hand = bool(result.multi_hand_landmarks)
        if found_hand:
            features = extract_frame_features(result.multi_hand_landmarks[0])
            saved_letter = self._collect_frame(features)
            self._recognize_frame(features)
            if saved_letter:
                self.message = f"Saved a training sample for {saved_letter}"
        else:
            self.sequence.clear()
            self.predictions.clear()
            self.transcriber.observe(None)
            self.current_letter = None
            self.confidence = 0.0
            if self.collection is not None:
                self.collection["missed_frames"] += 1
                if self.collection["missed_frames"] > 15:
                    self.collection = None
                    self.message = "Hand lost; recording cancelled"
            else:
                self.message = "No hand detected"

        payload = self._recognition_result(found_hand)
        payload["collection"] = self._collection_status()
        payload["training"] = self.status()
        return payload

    def _collect_frame(self, features):
        if self.collection is None:
            return None
        self.collection["frames"].append(features)
        self.collection["missed_frames"] = 0
        if len(self.collection["frames"]) == SEQUENCE_LENGTH:
            letter = self.collection["letter"]
            save_example(
                self.data_path,
                letter,
                encode_sequence(self.collection["frames"]),
            )
            self.sample_counts[letter] += 1
            self.collection = None
            return letter
        return None

    def _recognize_frame(self, features):
        self.sequence.append(features)
        if self.classifier is None:
            self.current_letter = None
            self.confidence = 0.0
            self.message = "Collect all letters and train the model"
            return
        if len(self.sequence) < SEQUENCE_LENGTH:
            self.current_letter = None
            self.confidence = 0.0
            self.message = "Hold the sign for recognition"
            return

        feature_row = encode_sequence(self.sequence).reshape(1, -1)
        probabilities = self.classifier.predict_proba(feature_row)[0]
        best_index = int(np.argmax(probabilities))
        confidence = float(probabilities[best_index])
        if confidence < self.min_confidence:
            self.predictions.clear()
            self.transcriber.observe(None)
            self.current_letter = None
            self.confidence = confidence
            self.message = "Sign not recognized"
            return

        self.predictions.append(
            (str(self.classifier.classes_[best_index]), confidence)
        )
        label = Counter(
            prediction for prediction, _ in self.predictions
        ).most_common(1)[0][0]
        self.current_letter = label
        self.confidence = max(
            score for prediction, score in self.predictions
            if prediction == label
        )
        self.transcriber.observe(label)
        self.message = f"Recognized letter {label}"

    def _collection_status(self):
        if self.collection is None:
            return {"active": False, "letter": None, "frames": 0}
        return {
            "active": True,
            "letter": self.collection["letter"],
            "frames": len(self.collection["frames"]),
        }

    def _recognition_result(self, found_hand):
        return {
            "hand_detected": found_hand,
            "letter": self.current_letter,
            "confidence": round(self.confidence, 3),
            "word": self.transcriber.word,
            "text": self.transcriber.text,
            "message": self.message,
        }

    def train(self):
        with self.lock:
            if self.collection is not None:
                raise ValueError("Finish or cancel recording before training.")
            try:
                train_model(
                    self.data_path,
                    self.model_path,
                    self.joblib,
                    self.classifier_type,
                )
            except SystemExit as exc:
                raise ValueError(str(exc)) from exc
            self.classifier = load_model(self.model_path, self.joblib)
            self.sequence.clear()
            self.predictions.clear()
            self.current_letter = None
            self.confidence = 0.0
            self.message = "Model trained; recognition is ready"
            return self.status()

    def close(self):
        with self.lock:
            self.hands.close()
