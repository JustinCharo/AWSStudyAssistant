import { uploadPdf } from "./api/pdfUpload.js";
import { submitAnswers } from "./api/grading.js";

const state = {
  view: "upload",
  selectedFile: null,
  documentId: null,
  questions: [],
  answers: {},
  gradingResult: null,
};

const els = {
  viewUpload: document.getElementById("view-upload"),
  viewQuestions: document.getElementById("view-questions"),
  viewResults: document.getElementById("view-results"),
  pdfInput: document.getElementById("pdf-input"),
  generateBtn: document.getElementById("generate-btn"),
  fileMeta: document.getElementById("file-meta"),
  uploadStatus: document.getElementById("upload-status"),
  questionList: document.getElementById("question-list"),
  submitBtn: document.getElementById("submit-btn"),
  questionsStatus: document.getElementById("questions-status"),
  overallScore: document.getElementById("overall-score"),
  resultList: document.getElementById("result-list"),
  resetBtn: document.getElementById("reset-btn"),
};

function formatFileSize(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function showStatus(el, message, type) {
  if (!message) {
    el.className = "status hidden";
    el.textContent = "";
    return;
  }
  el.className = `status ${type}`;
  el.textContent = message;
}

function setView(view) {
  state.view = view;
  els.viewUpload.classList.toggle("hidden", view !== "upload");
  els.viewQuestions.classList.toggle("hidden", view !== "questions");
  els.viewResults.classList.toggle("hidden", view !== "results");
}

function isPdfFile(file) {
  if (!file) return false;
  const byType = file.type === "application/pdf";
  const byName = /\.pdf$/i.test(file.name);
  return byType || byName;
}

function updateGenerateButton() {
  els.generateBtn.disabled = !state.selectedFile;
}

function updateSubmitButton() {
  if (!state.questions.length) {
    els.submitBtn.disabled = true;
    return;
  }
  const allAnswered = state.questions.every((q) => {
    const answer = state.answers[q.question_id];
    return typeof answer === "string" && answer.trim().length > 0;
  });
  els.submitBtn.disabled = !allAnswered;
}

function renderQuestions() {
  els.questionList.innerHTML = "";

  state.questions.forEach((q, index) => {
    const item = document.createElement("div");
    item.className = "question-item";

    const label = document.createElement("p");
    label.className = "question-label";
    label.textContent = `Question ${index + 1}`;

    const text = document.createElement("p");
    text.className = "question-text";
    text.textContent = q.question;

    item.appendChild(label);
    item.appendChild(text);

    const refParts = [];
    if (q.concept) refParts.push(q.concept);
    if (q.page != null) refParts.push(`Page ${q.page}`);
    if (refParts.length) {
      const pageRef = document.createElement("p");
      pageRef.className = "page-ref";
      pageRef.textContent = refParts.join(" · ");
      item.appendChild(pageRef);
    }

    const textarea = document.createElement("textarea");
    textarea.id = `answer-${q.question_id}`;
    textarea.setAttribute("aria-label", `Answer for question ${index + 1}`);
    textarea.placeholder = "Type your answer here...";
    textarea.value = state.answers[q.question_id] || "";
    textarea.addEventListener("input", () => {
      state.answers[q.question_id] = textarea.value;
      updateSubmitButton();
      showStatus(els.questionsStatus, "", "");
    });

    item.appendChild(textarea);
    els.questionList.appendChild(item);
  });

  updateSubmitButton();
}

function formatMissedConcepts(value) {
  if (value == null || value === "") return null;
  if (Array.isArray(value)) return value.filter(Boolean).join(", ");
  return String(value);
}

function findQuestionText(questionId) {
  const match = state.questions.find((q) => q.question_id === questionId);
  return match ? match.question : "";
}

function findStudentAnswer(questionId) {
  return state.answers[questionId] || "";
}

function renderResults() {
  const data = state.gradingResult || {};
  const results = Array.isArray(data.results) ? data.results : [];

  const overall =
    data.overall_score != null
      ? data.overall_score
      : results.reduce((sum, r) => sum + (Number(r.score) || 0), 0);

  const maxOverall = data.max_score != null ? Number(data.max_score) : results.length * 10;
  const percent = maxOverall > 0 ? Math.round((Number(overall) / maxOverall) * 100) : 0;

  els.overallScore.innerHTML = "";
  const overallLabel = document.createElement("p");
  overallLabel.className = "overall-label";
  overallLabel.textContent = "Overall score";

  const overallValue = document.createElement("p");
  overallValue.className = "overall-value";
  overallValue.textContent = `${overall} / ${maxOverall} (${percent}%)`;

  els.overallScore.appendChild(overallLabel);
  els.overallScore.appendChild(overallValue);

  els.resultList.innerHTML = "";

  if (!results.length) {
    const empty = document.createElement("p");
    empty.className = "instruction";
    empty.textContent = "Grading completed, but no per-question results were returned.";
    els.resultList.appendChild(empty);
    return;
  }

  results.forEach((r, index) => {
    const questionId = r.question_id != null ? String(r.question_id) : "";
    const questionText = r.question || findQuestionText(questionId) || `Question ${index + 1}`;
    const studentAnswer =
      r.student_answer != null ? r.student_answer : findStudentAnswer(questionId);
    const score = r.score != null ? r.score : "-";
    const match = state.questions.find((q) => q.question_id === questionId);
    const page = match ? match.page : null;
    const feedback = r.feedback || "";
    const missed = formatMissedConcepts(r.missed_concepts);
    const recommendation = r.recommendation || "";

    const item = document.createElement("div");
    item.className = "result-item";

    const heading = document.createElement("h3");
    heading.textContent = `Question ${index + 1}`;
    item.appendChild(heading);

    const qText = document.createElement("p");
    qText.className = "question-text";
    qText.textContent = questionText;
    item.appendChild(qText);

    const answerBlock = document.createElement("div");
    answerBlock.className = "result-meta";
    const answerLabel = document.createElement("strong");
    answerLabel.textContent = "Your answer";
    answerBlock.appendChild(answerLabel);
    const answerBody = document.createElement("div");
    answerBody.className = "student-answer";
    answerBody.textContent = studentAnswer || "(no answer)";
    answerBlock.appendChild(answerBody);
    item.appendChild(answerBlock);

    const scoreEl = document.createElement("p");
    scoreEl.className = "result-meta";
    scoreEl.innerHTML = `<strong>Score:</strong> ${score} / 10`;
    item.appendChild(scoreEl);

    if (r.error) {
      const errEl = document.createElement("p");
      errEl.className = "status error";
      errEl.textContent = `Could not grade this answer: ${r.error}`;
      item.appendChild(errEl);
    }

    if (feedback) {
      const feedbackEl = document.createElement("p");
      feedbackEl.className = "result-meta";
      feedbackEl.innerHTML = `<strong>Feedback:</strong> `;
      feedbackEl.appendChild(document.createTextNode(feedback));
      item.appendChild(feedbackEl);
    }

    if (missed) {
      const missedEl = document.createElement("p");
      missedEl.className = "result-meta";
      missedEl.innerHTML = `<strong>Concepts missed:</strong> `;
      missedEl.appendChild(document.createTextNode(missed));
      item.appendChild(missedEl);
    }

    if (recommendation) {
      const recEl = document.createElement("p");
      recEl.className = "result-meta";
      recEl.innerHTML = `<strong>Recommendation:</strong> `;
      recEl.appendChild(document.createTextNode(recommendation));
      item.appendChild(recEl);
    }

    if (page != null && r.score != null && r.score < 10) {
      const pageEl = document.createElement("p");
      pageEl.className = "page-ref";
      pageEl.textContent = `Review page ${page} of your notes.`;
      item.appendChild(pageEl);
    }

    els.resultList.appendChild(item);
  });
}

function resetApp() {
  state.selectedFile = null;
  state.documentId = null;
  state.questions = [];
  state.answers = {};
  state.gradingResult = null;

  els.pdfInput.value = "";
  els.fileMeta.textContent = "";
  showStatus(els.uploadStatus, "", "");
  showStatus(els.questionsStatus, "", "");
  els.questionList.innerHTML = "";
  els.resultList.innerHTML = "";
  els.overallScore.innerHTML = "";
  updateGenerateButton();
  updateSubmitButton();
  setView("upload");
}

async function handleGenerate() {
  if (!state.selectedFile) return;

  els.generateBtn.disabled = true;
  els.pdfInput.disabled = true;
  showStatus(els.uploadStatus, "Generating questions... this may take a moment.", "loading");

  try {
    const result = await uploadPdf(state.selectedFile);
    state.documentId = result.document_id;
    state.questions = result.questions;
    state.answers = {};
    state.questions.forEach((q) => {
      state.answers[q.question_id] = "";
    });

    showStatus(els.uploadStatus, "", "");
    renderQuestions();
    setView("questions");
  } catch (err) {
    showStatus(
      els.uploadStatus,
      err instanceof Error ? err.message : "Upload failed.",
      "error"
    );
  } finally {
    els.pdfInput.disabled = false;
    updateGenerateButton();
  }
}

async function handleSubmit() {
  els.submitBtn.disabled = true;
  showStatus(els.questionsStatus, "Grading your answers...", "loading");

  const answers = state.questions.map((q) => ({
    question_id: q.question_id,
    answer: (state.answers[q.question_id] || "").trim(),
  }));

  try {
    const result = await submitAnswers({
      document_id: state.documentId,
      answers,
    });
    state.gradingResult = result;
    showStatus(els.questionsStatus, "", "");
    renderResults();
    setView("results");
  } catch (err) {
    showStatus(
      els.questionsStatus,
      err instanceof Error ? err.message : "Grading failed.",
      "error"
    );
    updateSubmitButton();
  }
}

function onFileChange() {
  const file = els.pdfInput.files && els.pdfInput.files[0];
  showStatus(els.uploadStatus, "", "");

  if (!file) {
    state.selectedFile = null;
    els.fileMeta.textContent = "";
    updateGenerateButton();
    return;
  }

  if (!isPdfFile(file)) {
    state.selectedFile = null;
    els.pdfInput.value = "";
    els.fileMeta.textContent = "";
    updateGenerateButton();
    showStatus(els.uploadStatus, "Only PDF files are allowed.", "error");
    return;
  }

  state.selectedFile = file;
  els.fileMeta.textContent = `Selected: ${file.name} (${formatFileSize(file.size)})`;
  updateGenerateButton();
}

function init() {
  els.pdfInput.addEventListener("change", onFileChange);
  els.generateBtn.addEventListener("click", handleGenerate);
  els.submitBtn.addEventListener("click", handleSubmit);
  els.resetBtn.addEventListener("click", resetApp);

  updateGenerateButton();
  updateSubmitButton();
  setView("upload");
}

init();
