from collections import Counter

import cv2

from .constants import FSL_ALPHABET, SEQUENCE_LENGTH
from .features import encode_sequence, extract_frame_features


def draw_hand(frame, hand_landmarks, mp):
    mp.solutions.drawing_utils.draw_landmarks(
        frame,
        hand_landmarks,
        mp.solutions.hands.HAND_CONNECTIONS,
    )


def open_camera(source):
    camera = cv2.VideoCapture(source)
    if not camera.isOpened():
        camera.release()
        raise SystemExit(f"Cannot open video source: {source}")
    return camera


def alphabet_label_from_key(key):
    if 0 <= key < 128:
        label = chr(key).upper()
        if label in FSL_ALPHABET:
            return label
    return None


def should_quit_collection(key, collect_alphabet):
    return key == 27 or (
        not collect_alphabet and key in (ord("q"), ord("Q"))
    )


def collect_examples(args, mp, save_example):
    camera = open_camera(args.source)
    sample_counts = Counter()
    selected_label = args.collect
    capture_frames = []
    capturing = False
    missed_frames = 0
    hands_api = mp.solutions.hands
    try:
        with hands_api.Hands(
            static_image_mode=False,
            max_num_hands=1,
            min_detection_confidence=0.6,
            min_tracking_confidence=0.5,
        ) as hands:
            while True:
                ok, frame = camera.read()
                if not ok:
                    print("[collect] video source ended")
                    break
                frame = cv2.flip(frame, 1)
                result = hands.process(
                    cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                )
                found_hand = bool(result.multi_hand_landmarks)
                if found_hand:
                    draw_hand(frame, result.multi_hand_landmarks[0], mp)
                    if capturing:
                        capture_frames.append(
                            extract_frame_features(
                                result.multi_hand_landmarks[0]
                            )
                        )
                        missed_frames = 0
                        if len(capture_frames) == SEQUENCE_LENGTH:
                            save_example(
                                args.data,
                                selected_label,
                                encode_sequence(capture_frames),
                            )
                            sample_counts[selected_label] += 1
                            print(
                                f"[collect] saved letter {selected_label} "
                                f"({sample_counts[selected_label]} this session)"
                            )
                            capture_frames.clear()
                            capturing = False
                elif capturing:
                    missed_frames += 1
                    if missed_frames > 15:
                        capture_frames.clear()
                        capturing = False
                        print("[collect] hand lost; sequence cancelled")

                if args.collect_alphabet:
                    status = (
                        f"FSL letter: {selected_label or '-'} | "
                        f"samples: {sample_counts[selected_label] if selected_label else 0}"
                    )
                    instructions = (
                        "A-Z select | SPACE record | ESC quit"
                        if found_hand else
                        "No hand detected - show full hand in good light"
                    )
                else:
                    status = (
                        f"FSL letter: {selected_label} | "
                        f"samples: {sample_counts[selected_label]}"
                    )
                    instructions = (
                        "SPACE record | Q quit"
                        if found_hand else
                        "No hand detected - show full hand in good light"
                    )
                if capturing:
                    status += f" | recording {len(capture_frames)}/{SEQUENCE_LENGTH}"
                color = (0, 255, 0) if found_hand else (0, 0, 255)
                cv2.putText(frame, status, (10, 28),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)
                cv2.putText(frame, instructions, (10, 55),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.55,
                            (255, 255, 255), 2)
                cv2.imshow("Collect hand signs", frame)
                key = cv2.waitKey(1) & 0xFF
                if should_quit_collection(key, args.collect_alphabet):
                    break
                letter_key = alphabet_label_from_key(key)
                if args.collect_alphabet and letter_key:
                    selected_label = letter_key
                if key == ord(" "):
                    if selected_label is None:
                        print("[collect] choose a letter from A to Z first")
                        continue
                    capture_frames.clear()
                    capturing = True
                    missed_frames = 0
                    print(f"[collect] recording {selected_label}; show the "
                          "complete sign now")
    finally:
        camera.release()
        cv2.destroyAllWindows()
    total = sum(sample_counts.values())
    print(f"[collect] saved {total} letter sequences")
