const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ";
const API_BASE_URL = (window.SIGNWISE_API_BASE_URL || "").replace(/\/+$/, "");
const sessionKey = "signwise-session-id";
let CLIENT_SESSION_ID = sessionStorage.getItem(sessionKey);
if (!CLIENT_SESSION_ID) {
  CLIENT_SESSION_ID = crypto.randomUUID();
  sessionStorage.setItem(sessionKey, CLIENT_SESSION_ID);
}
const elements = Object.fromEntries(
  [
    "model-status", "camera-state", "camera-video", "video-empty",
    "scan-indicator", "detection-line", "camera-toggle", "camera-help", "notice",
    "current-letter", "confidence", "confidence-fill", "recognition-message",
    "current-word", "word-count", "transcript", "finish-word", "undo-letter",
    "clear-text", "guide-image", "guide-image-letter",
    "guide-letter", "guide-title", "guide-tip", "guide-position",
    "guide-previous", "guide-next",
  ].map((id) => [
    id.replace(/-([a-z])/g, (_, letter) => letter.toUpperCase()),
    document.getElementById(id),
  ]),
);

let cameraStream = null;
let cameraActive = false;
let framePending = false;
let selectedLetter = "A";
let frameDelay = 100;
const canvas = document.createElement("canvas");
const context = canvas.getContext("2d", { willReadFrequently: true });

function showNotice(message, success = false) {
  elements.notice.textContent = message;
  elements.notice.classList.toggle("success", success);
  elements.notice.hidden = !message;
}

async function requestJson(url, options = {}) {
  const headers = new Headers(options.headers || {});
  headers.set("X-Session-ID", CLIENT_SESSION_ID);
  const csrfToken = document.querySelector('meta[name="csrf-token"]')?.content;
  if (csrfToken) headers.set("X-CSRFToken", csrfToken);
  let response;
  try {
    response = await fetch(`${API_BASE_URL}${url}`, { ...options, headers });
  } catch {
    throw new Error("Could not reach the recognition server. Check its URL and availability.");
  }
  let payload;
  try {
    payload = await response.json();
  } catch {
    throw new Error(`Recognition server returned an invalid response (HTTP ${response.status}).`);
  }
  if (!response.ok) throw new Error(payload.error || "Request failed.");
  return payload;
}

function selectLetter(letter) {
  selectedLetter = letter;
  renderGuide();
}

function renderGuide() {
  const index = alphabet.indexOf(selectedLetter);
  elements.guideImage.src = `./static/guide/${selectedLetter}.jpg`;
  elements.guideImage.alt = `Public FSL alphabet example for letter ${selectedLetter}`;
  elements.guideImageLetter.textContent = selectedLetter;
  elements.guideLetter.textContent = selectedLetter;
  elements.guideTitle.textContent = `Copy the handshape for ${selectedLetter}`;
  elements.guideTip.textContent =
    selectedLetter === "J" || selectedLetter === "Z"
      ? "Match the handshape shown. Some versions of this letter also use movement, which a still image cannot show."
      : "Match the handshape and palm direction in the example, then hold your hand clearly in the camera frame.";
  elements.guidePosition.textContent = `${index + 1} / ${alphabet.length}`;
}

function renderModelStatus(status) {
  if (!status) return;
  elements.modelStatus.textContent = status.model_ready
    ? "MODEL READY"
    : "MODEL NEEDED";
  elements.modelStatus.classList.toggle("ready", status.model_ready);
  elements.modelStatus.classList.toggle("pending", !status.model_ready);
}

function renderRecognition(result) {
  if (result.letter) {
    elements.currentLetter.textContent = result.letter;
    elements.confidence.textContent = `${Math.round(result.confidence * 100)}%`;
    elements.confidenceFill.style.width = `${Math.min(100, result.confidence * 100)}%`;
  } else {
    elements.currentLetter.textContent = "—";
    elements.confidence.textContent = "—";
    elements.confidenceFill.style.width = "0";
  }
  elements.recognitionMessage.textContent = result.message || "Ready";
  elements.currentWord.textContent = result.word || "—";
  elements.wordCount.textContent =
    `${(result.word || "").length} ${(result.word || "").length === 1 ? "letter" : "letters"}`;
  elements.transcript.textContent = result.text || "Your finished words will appear here.";
  renderModelStatus(result.training);
}

async function refreshStatus() {
  try {
    renderModelStatus(await requestJson("/api/status"));
  } catch (error) {
    showNotice(error.message);
  }
}

async function startCamera() {
  if (!navigator.mediaDevices?.getUserMedia) {
    showNotice("Camera access requires HTTPS or localhost in a supported browser.");
    return;
  }
  try {
    cameraStream = await navigator.mediaDevices.getUserMedia({
      audio: false,
      video: { facingMode: "user", width: { ideal: 640 }, height: { ideal: 480 } },
    });
    elements.cameraVideo.srcObject = cameraStream;
    await elements.cameraVideo.play();
    cameraActive = true;
    elements.videoEmpty.hidden = true;
    elements.scanIndicator.hidden = false;
    elements.detectionLine.hidden = false;
    elements.cameraState.textContent = "CAMERA LIVE";
    elements.cameraState.classList.add("on");
    elements.cameraToggle.textContent = "Stop camera";
    elements.cameraHelp.textContent = "Camera frames are sent to the configured recognition server.";
    showNotice("Camera connected. Show one complete hand in frame.", true);
    frameLoop();
  } catch (error) {
    showNotice(`Could not start camera: ${error.message}`);
  }
}

function stopCamera() {
  cameraActive = false;
  if (cameraStream) {
    for (const track of cameraStream.getTracks()) track.stop();
    cameraStream = null;
  }
  elements.cameraVideo.srcObject = null;
  elements.videoEmpty.hidden = false;
  elements.scanIndicator.hidden = true;
  elements.detectionLine.hidden = true;
  elements.cameraState.textContent = "CAMERA OFF";
  elements.cameraState.classList.remove("on");
  elements.cameraToggle.textContent = "Start camera";
  elements.cameraHelp.textContent = "Keep your full hand visible with a clear background.";
}

async function frameLoop() {
  if (!cameraActive) return;
  if (!framePending && elements.cameraVideo.readyState >= 2) {
    framePending = true;
    try {
      const video = elements.cameraVideo;
      const maxWidth = 480;
      const ratio = Math.min(1, maxWidth / video.videoWidth);
      canvas.width = Math.max(1, Math.round(video.videoWidth * ratio));
      canvas.height = Math.max(1, Math.round(video.videoHeight * ratio));
      context.drawImage(video, 0, 0, canvas.width, canvas.height);
      const blob = await new Promise((resolve) =>
        canvas.toBlob(resolve, "image/jpeg", 0.78)
      );
      if (!blob) throw new Error("Could not encode the camera frame.");
      const result = await requestJson("/api/frame", {
        method: "POST",
        headers: { "Content-Type": "image/jpeg" },
        body: blob,
      });
      renderRecognition(result);
      frameDelay = 100;
    } catch (error) {
      showNotice(error.message);
      frameDelay = Math.min(frameDelay * 2, 5000);
    } finally {
      framePending = false;
    }
  }
  if (cameraActive) window.setTimeout(frameLoop, frameDelay);
}

async function textAction(action) {
  try {
    renderRecognition(await requestJson("/api/action", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action }),
    }));
  } catch (error) {
    showNotice(error.message);
  }
}

elements.cameraToggle.addEventListener("click", () =>
  cameraActive ? stopCamera() : startCamera()
);
elements.guidePrevious.addEventListener("click", () => {
  const index = (alphabet.indexOf(selectedLetter) + alphabet.length - 1) % alphabet.length;
  selectLetter(alphabet[index]);
});
elements.guideNext.addEventListener("click", () => {
  const index = (alphabet.indexOf(selectedLetter) + 1) % alphabet.length;
  selectLetter(alphabet[index]);
});
elements.finishWord.addEventListener("click", () => textAction("space"));
elements.undoLetter.addEventListener("click", () => textAction("backspace"));
elements.clearText.addEventListener("click", () => textAction("clear"));

document.addEventListener("keydown", (event) => {
  if (event.target.matches("input, select, textarea")) return;
  if (event.code === "Space") {
    event.preventDefault();
    textAction("space");
  } else if (event.key === "Backspace") {
    event.preventDefault();
    textAction("backspace");
  } else if (event.key.toLowerCase() === "c") {
    textAction("clear");
  }
});
window.addEventListener("beforeunload", stopCamera);

renderGuide();
refreshStatus();
