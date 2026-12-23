const video = document.getElementById("camera-video");
const canvas = document.getElementById("capture-canvas");
const startButton = document.getElementById("start-camera");
const stopButton = document.getElementById("stop-camera");
const switchCameraButton = document.getElementById("switch-camera");
const placeholder = document.getElementById("camera-placeholder");
const cameraFooter = document.getElementById("camera-footer");
const livePill = document.getElementById("live-pill");
const toast = document.getElementById("toast");
const speechToggle = document.getElementById("speech-toggle");
const studio = document.getElementById("studio");
const sequenceModelAvailable =
  studio.dataset.temporalModelAvailable === "true";
const sentenceSignList = document.getElementById("sentence-sign-list");
const translateSentenceButton = document.getElementById("translate-sentence");
const clearSentenceButton = document.getElementById("clear-sentence");
const sentenceTranslation = document.getElementById("sentence-translation");
const sentenceTranslationMeta = document.getElementById("sentence-translation-meta");
const speechSupported = "speechSynthesis" in window && "SpeechSynthesisUtterance" in window;
const audioPlaybackSupported = typeof Audio !== "undefined";
let speechEnabled = false;
let activeAudio = null;

let cameraStream = null;
let cameraFacingMode = "user";
let analysisTimer = null;
let isSendingFrame = false;
let toastTimer = null;
let missingVietnameseVoiceNotified = false;
let scanPhase = "scanning";
let gestureStartedAt = 0;
let lastMotionAt = 0;
let lastHandAt = 0;
let previousLandmarks = null;
let faceAnchor = null;
let faceStableSince = 0;
let gesturePredictions = [];
let gestureAudioUrls = new Map();
let gestureFrameCount = 0;
let spokenGestureLabel = null;
let gestureRawPredictions = [];
let gestureSequenceFeatures = [];
let latestGestureId = 0;
let sentenceGeneration = 0;
let sequencePredictionQueue = Promise.resolve();
let isPreviewingSequence = false;
let livePreviewDisplayLabel = null;
let livePreviewConfidence = null;
let livePreviewLabelHistory = [];
let livePreviewStableLabel = null;
let sentenceSigns = [];
let translationPending = false;
let translationRequestId = 0;
let mobileOverlayLabel = "";
let mobileOverlayCandidates = [];

const detectionHaloCanvas = document.getElementById("detection-halo");
let haloEnabled = true;
const settingsPrefix = "signtalk:settings:";
const accountUserId = studio.closest("[data-user-id]")?.dataset.userId || "";

function readAccountSetting(key, fallback) {
  try {
    const value = localStorage.getItem(`${settingsPrefix}${accountUserId}:${key}`);
    return value === null ? fallback : value === "true";
  } catch (error) {
    return fallback;
  }
}

function applyAccountSettings() {
  haloEnabled = readAccountSetting("halo", true);
  setSpeechEnabled(readAccountSetting("speech", false), false);
  const sentenceEnabled = readAccountSetting("sentence", false);
  const sentencePanel = document.getElementById("sentence-panel");
  if (sentencePanel) sentencePanel.hidden = !sentenceEnabled;
  if (!haloEnabled) clearDetectionHalo();
}

window.addEventListener("signtalk-settings-change", (event) => {
  const { key, value } = event.detail || {};
  if (key === "speech") setSpeechEnabled(value, true);
  if (key === "sentence") {
    const sentencePanel = document.getElementById("sentence-panel");
    if (sentencePanel) sentencePanel.hidden = !value;
  }
  if (key === "halo") {
    haloEnabled = value;
    if (!haloEnabled) clearDetectionHalo();
  }
});

function clearDetectionHalo() {
  if (!detectionHaloCanvas) return;
  const context = detectionHaloCanvas.getContext("2d");
  context.clearRect(0, 0, detectionHaloCanvas.width, detectionHaloCanvas.height);
}

function drawDetectionHalo(result) {
  if (!detectionHaloCanvas || !haloEnabled || !video.videoWidth || !video.videoHeight) {
    clearDetectionHalo();
    return;
  }
  const stage = document.getElementById("camera-stage");
  if (!stage) return;
  const bounds = stage.getBoundingClientRect();
  const pixelRatio = Math.min(window.devicePixelRatio || 1, 2);
  const width = Math.max(1, bounds.width);
  const height = Math.max(1, bounds.height);
  if (
    detectionHaloCanvas.width !== Math.round(width * pixelRatio) ||
    detectionHaloCanvas.height !== Math.round(height * pixelRatio)
  ) {
    detectionHaloCanvas.width = Math.round(width * pixelRatio);
    detectionHaloCanvas.height = Math.round(height * pixelRatio);
  }
  const context = detectionHaloCanvas.getContext("2d");
  context.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);
  context.clearRect(0, 0, width, height);

  const scale = Math.max(width / video.videoWidth, height / video.videoHeight);
  const renderedWidth = video.videoWidth * scale;
  const renderedHeight = video.videoHeight * scale;
  const offsetX = (width - renderedWidth) / 2;
  const offsetY = (height - renderedHeight) / 2;
  const mirrored = cameraFacingMode === "user";
  const mapPoint = (x, y) => {
    let screenX = offsetX + x * renderedWidth;
    if (mirrored) screenX = width - screenX;
    return [screenX, offsetY + y * renderedHeight];
  };
  context.save();
  context.strokeStyle = "rgba(93, 222, 255, .72)";
  context.fillStyle = "rgba(184, 244, 255, .72)";
  context.lineWidth = 0.55;
  context.shadowColor = "rgba(73, 205, 255, .55)";
  context.shadowBlur = 3;

  if (Array.isArray(result.face_landmarks) && result.face_landmarks.length >= 936) {
    const facePoints = [];
    for (let i = 0; i < 468; i += 1) {
      facePoints.push(mapPoint(
        result.face_landmarks[i * 2],
        result.face_landmarks[i * 2 + 1],
      ));
    }

    const edges = new Set();
    for (let i = 0; i < facePoints.length; i += 1) {
      const candidates = [];
      for (let j = 0; j < facePoints.length; j += 1) {
        if (i === j) continue;
        const distance = (facePoints[i][0] - facePoints[j][0]) ** 2
          + (facePoints[i][1] - facePoints[j][1]) ** 2;
        candidates.push([distance, j]);
      }
      candidates.sort((a, b) => a[0] - b[0]);
      for (const [, j] of candidates.slice(0, 2)) {
        const key = i < j ? `${i}-${j}` : `${j}-${i}`;
        edges.add(key);
      }
    }
    context.beginPath();
    for (const edge of edges) {
      const [i, j] = edge.split("-").map(Number);
      context.moveTo(facePoints[i][0], facePoints[i][1]);
      context.lineTo(facePoints[j][0], facePoints[j][1]);
    }
    context.stroke();

    context.fillStyle = "rgba(210, 248, 255, .72)";
    for (const [x, y] of facePoints) {
      context.beginPath();
      context.arc(x, y, 0.65, 0, Math.PI * 2);
      context.fill();
    }
  }
  context.restore();

  if (result.hands_detected && Array.isArray(result.hand_landmarks)) {
    const handConnections = [
      [0, 1, 2, 3, 4],
      [0, 5, 6, 7, 8],
      [5, 9, 13, 17],
      [9, 10, 11, 12],
      [13, 14, 15, 16],
      [17, 18, 19, 20],
      [0, 17],
    ];
    for (const start of [0, 42]) {
      const points = [];
      for (let index = start; index < start + 42; index += 2) {
        const x = result.hand_landmarks[index];
        const y = result.hand_landmarks[index + 1];
        if (
          typeof x === "number" &&
          typeof y === "number" &&
          (Math.abs(x) > 1e-6 || Math.abs(y) > 1e-6)
        ) {
          points.push(mapPoint(x, y));
        }
      }
      if (!points.length) continue;
      const handPoints = [];
      for (let offset = 0; offset < 21; offset += 1) {
        const x = result.hand_landmarks[start + offset * 2];
        const y = result.hand_landmarks[start + offset * 2 + 1];
        handPoints.push(
          typeof x === "number" && typeof y === "number" &&
          (Math.abs(x) > 1e-6 || Math.abs(y) > 1e-6)
            ? mapPoint(x, y)
            : null,
        );
      }

      context.save();
      context.strokeStyle = "rgba(96, 229, 255, .95)";
      context.fillStyle = "rgba(210, 249, 255, .96)";
      context.lineWidth = 1.7;
      context.shadowColor = "rgba(50, 210, 255, .9)";
      context.shadowBlur = 8;
      context.beginPath();
      for (const chain of handConnections) {
        for (let i = 0; i < chain.length - 1; i += 1) {
          const from = handPoints[chain[i]];
          const to = handPoints[chain[i + 1]];
          if (!from || !to) continue;
          context.moveTo(from[0], from[1]);
          context.lineTo(to[0], to[1]);
        }
      }
      context.stroke();
      context.shadowBlur = 5;
      for (const point of handPoints) {
        if (!point) continue;
        context.beginPath();
        context.arc(point[0], point[1], 3.1, 0, Math.PI * 2);
        context.fill();
        context.stroke();
      }
      context.restore();
    }
  }

  context.save();
  context.strokeStyle = "rgba(93, 222, 255, .78)";
  context.lineWidth = 1.1;
  const inset = 18;
  const corners = [
    [inset, inset, 1, 1],
    [width - inset, inset, -1, 1],
    [inset, height - inset, 1, -1],
    [width - inset, height - inset, -1, -1],
  ];
  for (const [x, y, sx, sy] of corners) {
    context.beginPath();
    context.moveTo(x + sx * 32, y);
    context.lineTo(x, y);
    context.lineTo(x, y + sy * 32);
    context.stroke();
  }
  context.restore();
}

function isLikelyMobileDevice() {
  const coarsePointer = window.matchMedia?.("(pointer: coarse)")?.matches;
  const mobileUserAgent =
    /Android|iPhone|iPad|iPod|Mobile/i.test(navigator.userAgent || "");
  return Boolean(coarsePointer || mobileUserAgent);
}

function getCaptureProfile() {
  const mobile = isLikelyMobileDevice();
  const memory = Number(navigator.deviceMemory) || 4;
  const cores = navigator.hardwareConcurrency || 4;
  const lowPower =
    Boolean(navigator.connection?.saveData) ||
    memory <= 2 ||
    cores <= 2;
  const highPower = !lowPower && (!mobile || memory >= 6);

  if (lowPower) {
    return {
      mobile,
      cameraWidth: mobile ? 640 : 640,
      cameraHeight: mobile ? 480 : 360,
      cameraFrameRate: mobile ? 24 : 24,
      captureWidth: 640,
      captureHeight: 480,
      jpegQuality: mobile ? 0.68 : 0.62,
      targetInterval: 120,
    };
  }

  if (highPower) {
    return {
      mobile,
      cameraWidth: mobile ? 1280 : 960,
      cameraHeight: mobile ? 720 : 540,
      cameraFrameRate: 30,
      captureWidth: mobile ? 960 : 640,
      captureHeight: mobile ? 720 : 480,
      jpegQuality: mobile ? 0.78 : 0.68,
      targetInterval: mobile ? 82 : 68,
    };
  }

  return {
    mobile,
    cameraWidth: mobile ? 960 : 640,
    cameraHeight: mobile ? 540 : 360,
    cameraFrameRate: 24,
    captureWidth: mobile ? 800 : 640,
    captureHeight: mobile ? 600 : 480,
    jpegQuality: mobile ? 0.72 : 0.66,
    targetInterval: mobile ? 100 : 82,
  };
}

const captureProfile = getCaptureProfile();
let captureIntervalMs = captureProfile.targetInterval;
let averageResponseMs = 0;

function getAdaptiveCaptureDelay() {
  if (document.hidden) return 250;
  if (averageResponseMs >= 700) return Math.max(160, captureIntervalMs + 60);
  if (averageResponseMs >= 450) return Math.max(120, captureIntervalMs + 30);
  if (averageResponseMs > 0 && averageResponseMs < 220) {
    return Math.max(captureProfile.targetInterval - 8, 58);
  }
  return captureIntervalMs;
}

function updateAdaptiveCaptureLatency(responseMs) {
  averageResponseMs =
    averageResponseMs > 0 ? averageResponseMs * 0.75 + responseMs * 0.25 : responseMs;
  if (averageResponseMs > 500) {
    captureIntervalMs = Math.min(180, captureIntervalMs + 15);
  } else if (averageResponseMs < 250) {
    captureIntervalMs = Math.max(
      captureProfile.targetInterval,
      captureIntervalMs - 5,
    );
  }
}

const MIN_GESTURE_MS = 1000;
const END_AFTER_STILL_MS = 750;
const END_AFTER_HAND_LOST_MS = 450;
const MAX_GESTURE_MS = 10000;
const LIVE_PREVIEW_MIN_FRAMES = 6;
const LIVE_PREVIEW_EVERY_FRAMES = 4;
const TEMPORAL_MIN_CONFIDENCE = 0.22;
const MOTION_THRESHOLD = 0.018;
const FACE_MOTION_THRESHOLD = 0.02;
const STILL_DETECTION_MS = 1800;
const MAX_SENTENCE_SIGNS = 60;

function showToast(message) {
  toast.textContent = message;
  toast.classList.add("visible");
  window.clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => toast.classList.remove("visible"), 4500);
}

function renderSentenceSigns() {
  sentenceSignList.replaceChildren();
  if (!sentenceSigns.length) {
    const emptyMessage = document.createElement("li");
    emptyMessage.className = "sentence-empty";
    emptyMessage.textContent = "Chưa có ký hiệu nào. Bật camera và thực hiện từng ký hiệu.";
    sentenceSignList.append(emptyMessage);
  } else {
    sentenceSigns.forEach((sign, index) => {
      const item = document.createElement("li");
      item.className = "sentence-sign";
      item.textContent = `${index + 1}. ${sign}`;
      sentenceSignList.append(item);
    });
  }
  translateSentenceButton.disabled = !sentenceSigns.length || translationPending;
  clearSentenceButton.disabled = !sentenceSigns.length;
}

function addSentenceSign(sign) {
  if (sentenceSigns.length >= MAX_SENTENCE_SIGNS) {
    showToast("Câu đã đạt giới hạn 60 ký hiệu. Hãy dịch hoặc xóa câu trước khi ký tiếp.");
    return;
  }
  sentenceSigns.push(sign);
  translationRequestId += 1;
  translationPending = false;
  sentenceTranslation.textContent = "Chọn “Dịch thành câu” để tra cứu corpus.";
  sentenceTranslationMeta.textContent = "";
  renderSentenceSigns();
}

function clearSentence() {
  sentenceSigns = [];
  sentenceGeneration += 1;
  translationRequestId += 1;
  translationPending = false;
  sentenceTranslation.textContent = "Câu tiếng Việt sẽ hiển thị tại đây.";
  sentenceTranslationMeta.textContent = "";
  renderSentenceSigns();
}

async function translateSentence() {
  if (!sentenceSigns.length || translationPending) return;
  const requestId = ++translationRequestId;
  translationPending = true;
  sentenceTranslation.textContent = "Đang tra cứu corpus Việt–VSL…";
  sentenceTranslationMeta.textContent = "";
  renderSentenceSigns();

  try {
    const response = await fetch("/api/translate", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRF-Token": document.getElementById("studio").dataset.csrfToken,
      },
      body: JSON.stringify({ signs: sentenceSigns }),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Không thể dịch câu.");
    if (requestId !== translationRequestId) return;

    if (result.matched) {
      sentenceTranslation.textContent = result.translation;
      sentenceTranslationMeta.textContent =
        `Câu VSL gần nhất: ${result.matched_vsl} · độ tương đồng ${Math.round(result.similarity * 100)}% (không phải xác suất đúng).`;
    } else if (result.ambiguous) {
      sentenceTranslation.textContent =
        "Corpus có nhiều câu tiếng Việt ứng với chuỗi ký hiệu này.";
      sentenceTranslationMeta.textContent =
        `Chuỗi VSL: ${result.matched_vsl}. Hãy bổ sung ngữ cảnh hoặc diễn đạt lại.`;
    } else {
      sentenceTranslation.textContent =
        "Chưa tìm được câu đủ gần trong corpus Việt–VSL.";
      sentenceTranslationMeta.textContent =
        `Câu VSL gần nhất: ${result.matched_vsl} · độ tương đồng ${Math.round(result.similarity * 100)}%.`;
    }
  } catch (error) {
    if (requestId === translationRequestId) {
      sentenceTranslation.textContent = "Không thể hoàn tất tra cứu câu.";
      sentenceTranslationMeta.textContent = "";
      showToast(error.message || "Không thể kết nối đến máy chủ dịch câu.");
    }
  } finally {
    if (requestId === translationRequestId) {
      translationPending = false;
      renderSentenceSigns();
    }
  }
}

function requestLiveTemporalPreview(sequence, fallbackLabel, gestureId) {
  if (!sequenceModelAvailable || isPreviewingSequence) return;
  isPreviewingSequence = true;
  const sequenceCopy = sequence.map((frame) => frame.slice());
  const frameCount = sequenceCopy.length;
  fetch("/api/predict_sequence", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRF-Token": studio.dataset.csrfToken,
    },
    body: JSON.stringify({
      sequence: sequenceCopy,
      fallback_label: fallbackLabel,
      preview: true,
    }),
  })
    .then(async (response) => {
      if (!response.ok) return null;
      return response.json();
    })
    .then((result) => {
      if (!result || scanPhase !== "recording" || gestureId !== latestGestureId) return;
      livePreviewDisplayLabel = result.display_label;
      livePreviewConfidence = typeof result.confidence === "number" ? result.confidence : null;
      if (
        livePreviewConfidence !== null &&
        livePreviewConfidence >= TEMPORAL_MIN_CONFIDENCE
      ) {
        livePreviewLabelHistory.push(result.display_label);
        if (livePreviewLabelHistory.length > 3) livePreviewLabelHistory.shift();
        const stablePreview = getWinningPrediction(livePreviewLabelHistory);
        if (
          stablePreview &&
          livePreviewLabelHistory.length >= 3 &&
          stablePreview[1] >= 3
        ) {
          livePreviewStableLabel = stablePreview[0];
          updateStableMobileOverlay(livePreviewStableLabel);
        }
      } else {
        livePreviewLabelHistory = [];
        livePreviewStableLabel = null;
      }
      const confidenceText = livePreviewConfidence !== null
        ? ` · ${Math.round(livePreviewConfidence * 100)}% tin cậy`
        : "";
      document.getElementById("result-word").innerHTML =
        `${escapeHtml(livePreviewStableLabel || result.display_label)}<span class="result-period">.</span>`;
      document.getElementById("result-description").textContent =
        `Đang nhận diện trực tiếp (Model 2) · ${frameCount} khung hình${confidenceText}`;
    })
    .catch(() => {})
    .finally(() => {
      isPreviewingSequence = false;
    });
}

function queueSequencePrediction(
  sequence,
  fallbackLabel,
  fallbackDisplayLabel,
  agreement,
  frameCount,
  gestureId,
) {
  const generation = sentenceGeneration;
  const sequenceCopy = sequence.map((frame) => frame.slice());
  const runPrediction = async () => {
    let finalDisplayLabel = fallbackDisplayLabel;
    let audioUrl = null;
    let usedTemporalModel = false;
    let confidence = null;
    try {
      const response = await fetch("/api/predict_sequence", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": studio.dataset.csrfToken,
        },
        body: JSON.stringify({
          sequence: sequenceCopy,
          fallback_label: fallbackLabel,
        }),
      });
      const result = await response.json();
      if (!response.ok) {
        throw new Error(result.error || "Không thể phân tích chuỗi chuyển động.");
      }
      finalDisplayLabel = result.display_label;
      audioUrl = result.audio_url;
      usedTemporalModel = result.used_temporal_model;
      confidence = typeof result.confidence === "number" ? result.confidence : null;
    } catch (error) {
      if (generation === sentenceGeneration) {
        showToast(error.message || "Không thể phân tích chuỗi chuyển động.");
      }
    }

    if (generation !== sentenceGeneration) return;
    let lowConfidence =
      usedTemporalModel && confidence !== null && confidence < TEMPORAL_MIN_CONFIDENCE;
    if (livePreviewStableLabel) {
      finalDisplayLabel = livePreviewStableLabel;
      audioUrl = gestureAudioUrls.get(livePreviewStableLabel) || audioUrl;
      lowConfidence = false;
    }
    if (lowConfidence) {
      showToast("Ký hiệu chưa đủ rõ (độ tin cậy thấp), hãy thực hiện lại.");
    } else {
      addSentenceSign(finalDisplayLabel);
    }
    if (gestureId !== latestGestureId) return;

    const confidenceSuffix = confidence !== null
      ? ` · ${Math.round(confidence * 100)}% tin cậy`
      : ` · ${agreement}% đồng thuận`;
    document.getElementById("result-word").innerHTML =
      `${escapeHtml(finalDisplayLabel)}<span class="result-period">.</span>`;
    document.getElementById("result-description").textContent =
      `${usedTemporalModel ? "Đã phân tích chuỗi (Model 2)" : "Dùng kết quả khung hình dự phòng"} · ${frameCount} khung hình${confidenceSuffix}`;
    if (!lowConfidence && finalDisplayLabel !== spokenGestureLabel) {
      speakResult(finalDisplayLabel, audioUrl);
      spokenGestureLabel = finalDisplayLabel;
    }
  };
  sequencePredictionQueue = sequencePredictionQueue.then(
    runPrediction,
    runPrediction,
  );
}

function updateSpeechToggle() {
  speechToggle.setAttribute("aria-pressed", String(speechEnabled));
  document.getElementById("speech-toggle-status").textContent =
    speechEnabled ? "Đang bật" : "Đang tắt";
}

function setSpeechEnabled(enabled, persist = true) {
  speechEnabled = enabled && (speechSupported || audioPlaybackSupported);
  updateSpeechToggle();
  if (persist) {
    try {
      localStorage.setItem(speechToggle.dataset.preferenceKey, String(speechEnabled));
    } catch (error) {
      showToast("Không thể lưu tùy chọn đọc trên trình duyệt này.");
    }
  }
  if (!speechEnabled) stopSpeechPlayback();
}

function stopSpeechPlayback() {
  if (speechSupported) window.speechSynthesis.cancel();
  if (activeAudio) {
    activeAudio.pause();
    activeAudio.currentTime = 0;
    activeAudio = null;
  }
}

function speakResult(word, audioUrl) {
  if (!speechEnabled) return;
  stopSpeechPlayback();
  if (audioUrl && audioPlaybackSupported) {
    const audio = new Audio(audioUrl);
    activeAudio = audio;
    const handleAudioError = () => {
      if (activeAudio !== audio) return;
      activeAudio = null;
      showToast("Không thể phát file âm thanh. Hãy kiểm tra kết nối và thiết bị âm thanh.");
    };
    audio.addEventListener("ended", () => {
      if (activeAudio === audio) activeAudio = null;
    }, { once: true });
    audio.addEventListener("error", handleAudioError, { once: true });
    const playback = audio.play();
    if (playback) playback.catch(handleAudioError);
    return;
  }
  if (!speechSupported) {
    showToast("Không có file âm thanh cho từ này và trình duyệt không hỗ trợ đọc văn bản.");
    return;
  }

  const speechText = word
    .normalize("NFC")
    .replace(/_/g, " ")
    .replace(/\p{Extended_Pictographic}/gu, "")
    .replace(/[\uFE0E\uFE0F\u200D]/g, "")
    .replace(/\s+/g, " ")
    .trim();
  const utterance = new SpeechSynthesisUtterance(speechText);
  utterance.lang = "vi-VN";
  utterance.rate = 0.95;
  const voices = window.speechSynthesis.getVoices();
  const vietnameseVoice = voices.find(
    (voice) => voice.lang.toLowerCase() === "vi-vn",
  ) || voices.find(
    (voice) => /^vi(?:-|$)/i.test(voice.lang),
  );
  if (!vietnameseVoice) {
    if (!missingVietnameseVoiceNotified) {
      showToast("Chưa tìm thấy giọng đọc tiếng Việt trên trình duyệt. Hãy cài gói giọng tiếng Việt trong hệ điều hành hoặc dùng file âm thanh có sẵn.");
      missingVietnameseVoiceNotified = true;
    }
    return;
  }
  utterance.voice = vietnameseVoice;
  utterance.onerror = (event) => {
    if (event.error !== "canceled" && event.error !== "interrupted") {
      showToast("Không thể phát âm kết quả. Hãy kiểm tra thiết bị âm thanh của bạn.");
    }
  };
  window.speechSynthesis.speak(utterance);
}

function initializeSpeechToggle() {
  if (!speechSupported && !audioPlaybackSupported) {
    speechToggle.disabled = true;
    document.getElementById("speech-toggle-status").textContent = "Trình duyệt không hỗ trợ";
    return;
  }
  try {
    setSpeechEnabled(
      localStorage.getItem(speechToggle.dataset.preferenceKey) === "true",
      false,
    );
  } catch (error) {
    setSpeechEnabled(false, false);
    showToast("Không thể đọc tùy chọn đọc đã lưu trên trình duyệt này.");
  }
}

function setDetectionStatus(result) {
  const status = document.getElementById("detection-status");
  if (scanPhase === "recording") {
    status.textContent = "Đang nhận diện trực tiếp…";
    return;
  }
  if (result.hands_detected && result.face_detected) {
    status.textContent = "Đã nhận diện tay — hãy thực hiện ký hiệu";
  } else if (result.hands_detected) {
    status.textContent = "Đã nhận diện tay — hãy thực hiện ký hiệu";
  } else if (result.face_detected) {
    status.textContent = "Đang tìm bàn tay…";
  } else {
    status.textContent = "Đưa tay vào khung hình";
  }
}

function measureMotion(current, previous) {
  if (!previous || current.length !== previous.length) return Infinity;
  let total = 0;
  let count = 0;
  for (let index = 0; index < current.length; index += 2) {
    const currentPresent = Math.abs(current[index]) + Math.abs(current[index + 1]) > 1e-6;
    const previousPresent = Math.abs(previous[index]) + Math.abs(previous[index + 1]) > 1e-6;
    if (!currentPresent && !previousPresent) continue;
    if (currentPresent !== previousPresent) {
      total += 0.1;
    } else {
      total += Math.hypot(
        current[index] - previous[index],
        current[index + 1] - previous[index + 1],
      );
    }
    count += 1;
  }
  return count ? total / count : 0;
}

function resetGesture() {
  latestGestureId += 1;
  scanPhase = "scanning";
  gestureStartedAt = 0;
  lastMotionAt = 0;
  lastHandAt = 0;
  previousLandmarks = null;
  gesturePredictions = [];
  gestureRawPredictions = [];
  gestureSequenceFeatures = [];
  gestureAudioUrls = new Map();
  gestureFrameCount = 0;
  spokenGestureLabel = null;
  livePreviewLabelHistory = [];
  livePreviewStableLabel = null;
  livePreviewDisplayLabel = null;
  livePreviewConfidence = null;
  mobileOverlayLabel = "";
  mobileOverlayCandidates = [];
  updateMobileRecognitionOverlay("");
  document.getElementById("camera-tip").innerHTML =
    "<span>✧</span> Đưa tay vào khung hình để xem kết quả nhận diện trực tiếp.";
  document.getElementById("result-word").innerHTML =
    `Sẵn sàng<span class="result-period">.</span>`;
  document.getElementById("result-description").textContent =
    "Kết quả sẽ cập nhật ngay khi SignTalk nhận diện được ký hiệu.";
  document.getElementById("analysis-status").innerHTML = "<i></i> Đang chờ ký hiệu";
  document.getElementById("face-status").textContent = "—";
  document.getElementById("hands-status").textContent = "—";
  document.getElementById("live-pill").innerHTML = "<i></i> ĐANG QUÉT";
}

function updateMobileRecognitionOverlay(label) {
  if (window.matchMedia("(max-width: 560px)").matches) {
    const overlay = document.getElementById("mobile-recognition-result");
    if (!overlay) return;
    overlay.hidden = !label;
    document.getElementById("mobile-result-word").textContent = label || "Sẵn sàng";
  }
}

function updateStableMobileOverlay(label) {
  if (!label) return;
  mobileOverlayCandidates.push(label);
  if (mobileOverlayCandidates.length > 5) mobileOverlayCandidates.shift();
  const winning = getWinningPrediction(mobileOverlayCandidates);
  if (
    mobileOverlayCandidates.length >= 4 &&
    winning &&
    winning[1] >= 3 &&
    winning[0] !== mobileOverlayLabel
  ) {
    mobileOverlayLabel = winning[0];
    updateMobileRecognitionOverlay(mobileOverlayLabel);
  }
}

function getWinningPrediction(predictions) {
  const counts = new Map();
  for (const label of predictions) {
    counts.set(label, (counts.get(label) || 0) + 1);
  }
  return [...counts.entries()].sort((a, b) => b[1] - a[1])[0] || null;
}

function getStableSpeechLabel(predictions) {
  const recent = predictions.slice(-4);
  if (recent.length < 3) return null;
  const winner = getWinningPrediction(recent);
  return winner && winner[1] >= Math.ceil(recent.length * 0.75)
    ? winner[0]
    : null;
}

function updatePersonStillness(result, now) {
  if (!result.face_detected || !result.face_center) {
    faceAnchor = null;
    faceStableSince = 0;
    document.getElementById("result-word").innerHTML =
      `Đang chờ<span class="result-period">.</span>`;
    document.getElementById("result-description").textContent =
      "Đưa khuôn mặt vào khung hình để theo dõi trạng thái.";
    document.getElementById("analysis-status").innerHTML = "<i></i> Đang chờ người";
    document.getElementById("detection-status").textContent = "Chưa phát hiện người";
    document.getElementById("live-pill").innerHTML = "<i></i> ĐANG QUÉT";
    return;
  }

  const currentCenter = result.face_center;
  if (!faceAnchor) {
    faceAnchor = currentCenter;
    faceStableSince = now;
  } else if (Math.hypot(
    currentCenter[0] - faceAnchor[0],
    currentCenter[1] - faceAnchor[1],
  ) > FACE_MOTION_THRESHOLD) {
    faceAnchor = currentCenter;
    faceStableSince = now;
  }

  if (now - faceStableSince >= STILL_DETECTION_MS) {
    document.getElementById("result-word").innerHTML =
      `Đứng yên<span class="result-period">.</span>`;
    document.getElementById("result-description").textContent =
      "Không phát hiện chuyển động rõ trong khung hình.";
    document.getElementById("analysis-status").innerHTML = "<i></i> Đứng yên";
    document.getElementById("detection-status").textContent = "Đứng yên";
    document.getElementById("camera-tip").innerHTML =
      "<span>✧</span> SignTalk đang theo dõi; kết quả sẽ đổi khi bạn di chuyển hoặc làm ký hiệu.";
    document.getElementById("live-pill").innerHTML = "<i></i> ĐỨNG YÊN";
    return;
  }

  document.getElementById("result-word").innerHTML =
    `Đang quan sát<span class="result-period">.</span>`;
  document.getElementById("result-description").textContent =
    "SignTalk đang theo dõi chuyển động của bạn.";
  document.getElementById("analysis-status").innerHTML = "<i></i> Đang theo dõi";
  document.getElementById("detection-status").textContent = "Đang theo dõi chuyển động";
  document.getElementById("live-pill").innerHTML = "<i></i> ĐANG QUÉT";
}

function finishGesture(message) {
  if (scanPhase !== "recording") return;
  scanPhase = "scanning";
  const winner = getWinningPrediction(gesturePredictions);
  const rawWinner = getWinningPrediction(gestureRawPredictions);
  const agreement = winner ? Math.round((winner[1] / gesturePredictions.length) * 100) : 0;

  if (winner) {
    const stablePrediction = gesturePredictions.length >= 3 && agreement >= 60;
    if (
      sequenceModelAvailable &&
      gestureSequenceFeatures.length >= 4 &&
      rawWinner
    ) {
      document.getElementById("result-word").innerHTML =
        `${escapeHtml(livePreviewStableLabel || livePreviewDisplayLabel || winner[0])}<span class="result-period">.</span>`;
      document.getElementById("result-description").textContent =
        `Đang phân tích ${gestureSequenceFeatures.length} khung hình chuyển động…`;
      queueSequencePrediction(
        gestureSequenceFeatures,
        rawWinner[0],
        winner[0],
        agreement,
        gestureFrameCount,
        latestGestureId,
      );
    } else if (stablePrediction) {
      addSentenceSign(winner[0]);
      document.getElementById("result-word").innerHTML =
        `${escapeHtml(winner[0])}<span class="result-period">.</span>`;
      document.getElementById("result-description").textContent =
        `Đã tổng hợp ${gestureFrameCount} khung hình · ${agreement}% khung hình đồng thuận`;
      if (winner[0] !== spokenGestureLabel) {
        speakResult(winner[0], gestureAudioUrls.get(winner[0]));
        spokenGestureLabel = winner[0];
      }
    } else {
      showToast("Ký hiệu chưa đủ ổn định nên chưa được thêm vào câu.");
      document.getElementById("result-word").innerHTML =
        `${escapeHtml(winner[0])}<span class="result-period">.</span>`;
      document.getElementById("result-description").textContent =
        `Đã tổng hợp ${gestureFrameCount} khung hình · ${agreement}% khung hình đồng thuận`;
    }
  } else {
    document.getElementById("result-word").innerHTML =
      `Chưa nhận diện<span class="result-period">.</span>`;
    document.getElementById("result-description").textContent =
      "Chưa đủ dữ liệu để nhận diện. Hãy đưa tay rõ hơn vào khung hình rồi thử lại.";
  }
  document.getElementById("analysis-status").innerHTML = "<i></i> Đang tiếp tục quét";
  document.getElementById("detection-status").textContent = "Đang chờ ký hiệu tiếp theo";
  document.getElementById("camera-tip").innerHTML =
    `<span>✧</span> ${message || "Kết quả đã tổng hợp; SignTalk đang tự động nhận diện ký hiệu tiếp theo."}`;
  document.getElementById("live-pill").innerHTML = "<i></i> ĐANG QUÉT";
}

function consumeFrame(result) {
  const now = performance.now();
  drawDetectionHalo(result);
  document.getElementById("face-status").textContent =
    result.face_detected ? "Đã phát hiện" : "Chưa phát hiện";
  document.getElementById("hands-status").textContent =
    result.hands_detected ? "Đã phát hiện" : "Chưa phát hiện";

  setDetectionStatus(result);

  if (result.hands_detected && result.label) {
    faceAnchor = null;
    faceStableSince = 0;
    if (scanPhase === "scanning") {
      scanPhase = "recording";
      gestureStartedAt = now;
      lastMotionAt = now;
      latestGestureId += 1;
      previousLandmarks = null;
      gesturePredictions = [];
      gestureRawPredictions = [];
      gestureSequenceFeatures = [];
      gestureAudioUrls = new Map();
      gestureFrameCount = 0;
      spokenGestureLabel = null;
      livePreviewDisplayLabel = null;
      livePreviewConfidence = null;
      livePreviewLabelHistory = [];
      livePreviewStableLabel = null;
      document.getElementById("analysis-status").innerHTML = "<i></i> Đang ghi nhận động tác";
      document.getElementById("live-pill").innerHTML = "<i></i> ĐANG GHI NHẬN";
      document.getElementById("camera-tip").innerHTML =
        "<span>✧</span> Kết quả ký hiệu đang được cập nhật theo thời gian thực.";
    }

    const motion = measureMotion(result.hand_landmarks, previousLandmarks);
    if (motion > MOTION_THRESHOLD) lastMotionAt = now;
    previousLandmarks = result.hand_landmarks;
    lastHandAt = now;
    gesturePredictions.push(result.display_label);
    gestureRawPredictions.push(result.label);
    if (sequenceModelAvailable && result.sequence_features) {
      gestureSequenceFeatures.push(result.sequence_features);
    }
    if (result.audio_url) {
      gestureAudioUrls.set(result.display_label, result.audio_url);
    }
    gestureFrameCount += 1;
    const winner = getWinningPrediction(gesturePredictions);
    if (
      sequenceModelAvailable &&
      gestureSequenceFeatures.length >= LIVE_PREVIEW_MIN_FRAMES &&
      (gestureSequenceFeatures.length - LIVE_PREVIEW_MIN_FRAMES) % LIVE_PREVIEW_EVERY_FRAMES === 0
    ) {
      requestLiveTemporalPreview(
        gestureSequenceFeatures,
        winner ? result.label : null,
        latestGestureId,
      );
    }
    if (!sequenceModelAvailable || !livePreviewDisplayLabel) {
      if (winner) {
        updateStableMobileOverlay(winner[0]);
        document.getElementById("result-word").innerHTML =
          `${escapeHtml(winner[0])}<span class="result-period">.</span>`;
        document.getElementById("result-description").textContent =
          `Đang nhận diện trực tiếp · ${gestureFrameCount} khung hình`;
      }
    }
    const stableSpeechLabel = getStableSpeechLabel(gesturePredictions);
    if (
      !sequenceModelAvailable &&
      stableSpeechLabel &&
      stableSpeechLabel !== spokenGestureLabel
    ) {
      speakResult(stableSpeechLabel, gestureAudioUrls.get(stableSpeechLabel));
      spokenGestureLabel = stableSpeechLabel;
    }
    document.getElementById("analysis-status").innerHTML = "<i></i> Đang nhận diện trực tiếp";
  } else if (scanPhase === "recording") {
    previousLandmarks = null;
  } else {
    updatePersonStillness(result, now);
  }

  if (scanPhase !== "recording") return;
  const elapsed = now - gestureStartedAt;
  const handMissingFor = now - lastHandAt;
  const stillFor = now - lastMotionAt;
  if (
    elapsed >= MAX_GESTURE_MS ||
    (elapsed >= MIN_GESTURE_MS &&
      (handMissingFor >= END_AFTER_HAND_LOST_MS || stillFor >= END_AFTER_STILL_MS))
  ) {
    finishGesture();
  }
}

async function analyzeFrame() {
  if (
    !cameraStream ||
    isSendingFrame
  ) return;
  if (video.readyState < HTMLMediaElement.HAVE_CURRENT_DATA) {
    analysisTimer = window.setTimeout(analyzeFrame, getAdaptiveCaptureDelay());
    return;
  }
  isSendingFrame = true;
  const requestStartedAt = performance.now();
  const MAX_CAPTURE_WIDTH = captureProfile.captureWidth;
  const MAX_CAPTURE_HEIGHT = captureProfile.captureHeight;
  const scale = Math.min(
    1,
    MAX_CAPTURE_WIDTH / video.videoWidth,
    MAX_CAPTURE_HEIGHT / video.videoHeight,
  );
  canvas.width = Math.max(1, Math.round(video.videoWidth * scale));
  canvas.height = Math.max(1, Math.round(video.videoHeight * scale));
  const context = canvas.getContext("2d", { alpha: false });
  context.setTransform(1, 0, 0, 1, 0, 0);
  context.drawImage(video, 0, 0, canvas.width, canvas.height);

  try {
    const jpegQuality = captureProfile.jpegQuality;
    const frame = await new Promise((resolve) =>
      canvas.toBlob(resolve, "image/jpeg", jpegQuality),
    );
    if (!frame) throw new Error("Không thể tạo ảnh từ camera.");
    const response = await fetch("/api/predict", {
      method: "POST",
      headers: {
        "Content-Type": "image/jpeg",
        "X-CSRF-Token": studio.dataset.csrfToken,
      },
      body: frame,
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Không thể phân tích hình ảnh.");

    updateAdaptiveCaptureLatency(performance.now() - requestStartedAt);
    consumeFrame(result);
  } catch (error) {
    showToast(error.message || "Có lỗi khi kết nối đến máy chủ.");
    stopCamera();
  } finally {
    isSendingFrame = false;
    if (cameraStream) {
      analysisTimer = window.setTimeout(analyzeFrame, getAdaptiveCaptureDelay());
    }
  }
}

function escapeHtml(value) {
  const element = document.createElement("span");
  element.textContent = value;
  return element.innerHTML;
}

function getCameraFacingMode(stream, fallback) {
  const track = stream?.getVideoTracks?.()[0];
  const facingMode = track?.getSettings?.()?.facingMode;
  return facingMode === "user" || facingMode === "environment"
    ? facingMode
    : fallback;
}

function getCameraFacingModeFromLabel(label) {
  if (/back|rear|environment|facing\s*back/i.test(label)) return "environment";
  if (/front|user|selfie|facetime|facing\s*front/i.test(label)) return "user";
  return null;
}

function getCameraConstraints(deviceId, facingMode) {
  const profile = getCaptureProfile();
  const videoConstraints = {
    width: { ideal: profile.cameraWidth },
    height: { ideal: profile.cameraHeight },
    frameRate: { ideal: profile.cameraFrameRate, max: profile.cameraFrameRate },
  };
  if (deviceId) {
    videoConstraints.deviceId = { exact: deviceId };
  } else {
    videoConstraints.facingMode = { ideal: facingMode };
  }
  return { audio: false, video: videoConstraints };
}

function getCameraSwitchErrorMessage(error) {
  if (error.name === "NotAllowedError" || error.name === "PermissionDeniedError") {
    return "Trình duyệt chưa cho phép truy cập camera. Hãy kiểm tra quyền camera của trang.";
  }
  if (error.name === "NotReadableError" || error.name === "AbortError") {
    return "Camera đang bận hoặc chưa sẵn sàng. Hãy đóng ứng dụng khác đang dùng camera rồi thử lại.";
  }
  if (error.name === "NotFoundError" || error.name === "OverconstrainedError") {
    return "Trình duyệt không mở được camera còn lại. Lỗi này không khẳng định điện thoại không có camera sau.";
  }
  return "Không thể đổi camera. Hãy thử lại hoặc tải lại trang.";
}

async function startCamera() {
  if (!navigator.mediaDevices?.getUserMedia) {
    showToast("Trình duyệt không hỗ trợ camera. Hãy mở SignTalk bằng Chrome hoặc Edge.");
    return;
  }
  startButton.disabled = true;
  startButton.textContent = "Đang kết nối…";
  try {
    cameraStream = await navigator.mediaDevices.getUserMedia(
      getCameraConstraints("", cameraFacingMode),
    );
    cameraFacingMode = getCameraFacingMode(cameraStream, cameraFacingMode);
    video.srcObject = cameraStream;
    video.classList.toggle("is-mirrored", cameraFacingMode === "user");
    await video.play();
    placeholder.hidden = true;
    cameraFooter.hidden = false;
    startButton.hidden = true;
    stopButton.hidden = false;
    switchCameraButton.hidden = false;
    livePill.classList.add("is-live");
    livePill.innerHTML = "<i></i> ĐANG HOẠT ĐỘNG";
    resetGesture();
    updateMobileRecognitionOverlay("Sẵn sàng");
    analyzeFrame();
  } catch (error) {
    if (cameraStream) cameraStream.getTracks().forEach((track) => track.stop());
    cameraStream = null;
    video.srcObject = null;
    startButton.disabled = false;
    startButton.innerHTML = "<span>▣</span> Bật camera";
    let message = "Không thể bật camera. Hãy kiểm tra quyền truy cập camera.";
    if (error.name === "NotAllowedError" || error.name === "PermissionDeniedError") {
      message = "Bạn chưa cấp quyền camera. Hãy cho phép truy cập camera trong trình duyệt.";
    } else if (error.name === "NotFoundError" || error.name === "DevicesNotFoundError") {
      message = "Không tìm thấy camera trên thiết bị này.";
    }
    showToast(message);
  }
}

async function switchCamera() {
  if (!cameraStream || !navigator.mediaDevices?.getUserMedia) return;
  const activeStream = cameraStream;
  const activeTrack = activeStream.getVideoTracks()[0];
  const activeSettings = activeTrack?.getSettings?.() || {};
  const currentDeviceId = activeSettings.deviceId || "";
  let nextStream = null;
  switchCameraButton.disabled = true;

  try {
    let cameras = [];
    if (navigator.mediaDevices.enumerateDevices) {
      try {
        cameras = (await navigator.mediaDevices.enumerateDevices()).filter(
          (device) => device.kind === "videoinput",
        );
      } catch (error) {
        console.warn(
          "Could not enumerate cameras; falling back to facingMode.",
          error,
        );
      }
    }

    const activeCamera = cameras.find(
      (device) => device.deviceId === currentDeviceId,
    );
    const currentFacingMode =
      activeSettings.facingMode ||
      getCameraFacingModeFromLabel(activeCamera?.label || "") ||
      cameraFacingMode;
    const nextFacingMode = currentFacingMode === "user" ? "environment" : "user";
    const targetLabelPattern =
      nextFacingMode === "environment"
        ? /back|rear|environment|facing\s*back/i
        : /front|user|selfie|facetime|facing\s*front/i;
    const alternateCameras = currentDeviceId
      ? cameras.filter(
          (device) =>
            device.deviceId && device.deviceId !== currentDeviceId,
        )
      : [];
    const targetCamera = alternateCameras.find((device) =>
      targetLabelPattern.test(device.label),
    );

    if (cameraStream !== activeStream) return;

    activeStream.getTracks().forEach((track) => track.stop());
    video.srcObject = null;

    if (targetCamera) {
      try {
        nextStream = await navigator.mediaDevices.getUserMedia(
          getCameraConstraints(targetCamera.deviceId, nextFacingMode),
        );
      } catch (error) {
        console.warn(
          "Could not open the selected camera by device ID; trying facingMode.",
          error,
        );
        nextStream = await navigator.mediaDevices.getUserMedia(
          getCameraConstraints("", nextFacingMode),
        );
      }
    } else {
      nextStream = await navigator.mediaDevices.getUserMedia(
        getCameraConstraints("", nextFacingMode),
      );
    }

    if (cameraStream !== activeStream) {
      nextStream.getTracks().forEach((track) => track.stop());
      return;
    }

    const nextDeviceId =
      nextStream.getVideoTracks()[0]?.getSettings?.()?.deviceId || "";
    if (currentDeviceId && nextDeviceId === currentDeviceId) {
      throw new Error("The browser selected the camera that was already active.");
    }

    video.srcObject = nextStream;
    await video.play();
    if (cameraStream !== activeStream) {
      nextStream.getTracks().forEach((track) => track.stop());
      video.srcObject = null;
      return;
    }
    cameraStream = nextStream;
    cameraFacingMode = getCameraFacingMode(nextStream, nextFacingMode);
    video.classList.toggle("is-mirrored", cameraFacingMode === "user");
    resetGesture();
    updateMobileRecognitionOverlay("Sẵn sàng");
    if (cameraFacingMode === "environment") {
      document.getElementById("camera-tip").innerHTML =
        "<span>✧</span> Camera sau: đặt tay cách camera 0.5–1 m, giữ đủ sáng và tránh vật/âm mờ ở nền.";
      showToast("Camera sau đã bật. Đặt tay rõ trong khung; độ chính xác phụ thuộc dữ liệu mẫu và góc quay.");
    }
  } catch (error) {
    if (nextStream) nextStream.getTracks().forEach((track) => track.stop());
    if (cameraStream === activeStream) {
      let restoredStream = null;
      const currentFacingMode = activeSettings.facingMode || cameraFacingMode;
      try {
        if (currentDeviceId) {
          try {
            restoredStream = await navigator.mediaDevices.getUserMedia(
              getCameraConstraints(currentDeviceId, currentFacingMode),
            );
          } catch (restoreError) {
            console.warn(
              "Could not restore the previous camera by device ID; trying facingMode.",
              restoreError,
            );
            restoredStream = await navigator.mediaDevices.getUserMedia(
              getCameraConstraints("", currentFacingMode),
            );
          }
        } else {
          restoredStream = await navigator.mediaDevices.getUserMedia(
            getCameraConstraints("", currentFacingMode),
          );
        }

        if (cameraStream !== activeStream) {
          restoredStream.getTracks().forEach((track) => track.stop());
          return;
        }
        video.srcObject = restoredStream;
        await video.play();
        if (cameraStream !== activeStream) {
          restoredStream.getTracks().forEach((track) => track.stop());
          video.srcObject = null;
          return;
        }
        cameraStream = restoredStream;
        cameraFacingMode = getCameraFacingMode(
          restoredStream,
          currentFacingMode,
        );
        video.classList.toggle("is-mirrored", cameraFacingMode === "user");
      } catch (restoreError) {
        if (restoredStream) {
          restoredStream.getTracks().forEach((track) => track.stop());
        }
        if (cameraStream !== activeStream) return;
        console.error("Could not switch or restore the camera.", error, restoreError);
        stopCamera();
        showToast(
          "Không đổi được camera và cũng không khôi phục được camera hiện tại. Hãy bật camera lại.",
        );
        return;
      }
    }
    showToast(getCameraSwitchErrorMessage(error));
  } finally {
    switchCameraButton.disabled = false;
  }
}

function stopCamera() {
  if (analysisTimer) window.clearTimeout(analysisTimer);
  analysisTimer = null;
  stopSpeechPlayback();
  if (cameraStream) cameraStream.getTracks().forEach((track) => track.stop());
  cameraStream = null;
  cameraFacingMode = "user";
  video.srcObject = null;
  video.classList.remove("is-mirrored");
  placeholder.hidden = false;
  cameraFooter.hidden = true;
  startButton.hidden = false;
  startButton.disabled = false;
  startButton.innerHTML = "<span>▣</span> Bật camera";
  stopButton.hidden = true;
  switchCameraButton.hidden = true;
  livePill.classList.remove("is-live");
  livePill.innerHTML = "<i></i> CHỜ KẾT NỐI";
  document.getElementById("analysis-status").textContent = "Chưa bắt đầu";
  document.getElementById("face-status").textContent = "—";
  document.getElementById("hands-status").textContent = "—";
  clearDetectionHalo();
  scanPhase = "scanning";
  updateMobileRecognitionOverlay("");
}

startButton.addEventListener("click", startCamera);
stopButton.addEventListener("click", stopCamera);
switchCameraButton.addEventListener("click", switchCamera);
const mobileMenuTrigger = document.getElementById("mobile-menu-trigger");
const mobileAppMenu = document.getElementById("mobile-app-menu");
const mobileMenuClose = document.getElementById("mobile-menu-close");

function setMobileMenu(open) {
  if (!mobileAppMenu || !mobileMenuTrigger) return;
  mobileAppMenu.hidden = !open;
  mobileMenuTrigger.setAttribute("aria-expanded", String(open));
}

mobileMenuTrigger?.addEventListener("click", () =>
  setMobileMenu(mobileAppMenu?.hidden !== false),
);
mobileMenuClose?.addEventListener("click", () => setMobileMenu(false));
window.addEventListener("resize", () => {
  if (!window.matchMedia("(max-width: 560px)").matches) setMobileMenu(false);
});
speechToggle.addEventListener("click", () => setSpeechEnabled(!speechEnabled));
translateSentenceButton.addEventListener("click", translateSentence);
clearSentenceButton.addEventListener("click", clearSentence);
window.addEventListener("pagehide", stopCamera);
document.addEventListener("visibilitychange", () => {
  if (document.hidden) {
    if (analysisTimer) window.clearTimeout(analysisTimer);
    analysisTimer = null;
    return;
  }
  if (cameraStream && !isSendingFrame && !analysisTimer) {
    analysisTimer = window.setTimeout(analyzeFrame, 0);
  }
});
initializeSpeechToggle();
applyAccountSettings();
renderSentenceSigns();
