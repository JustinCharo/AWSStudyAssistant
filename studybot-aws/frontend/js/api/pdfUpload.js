import { callApi } from "../config.js";

// first non-empty value among several possible key names
function pick(obj, keys) {
  for (const key of keys) {
    if (obj != null && obj[key] != null && obj[key] !== "") {
      return obj[key];
    }
  }
  return undefined;
}

export function normalizeQuestion(raw, index) {
  const questionId =
    pick(raw, ["question_id", "questionId", "question id", "id"]) ??
    `q${String(index + 1).padStart(3, "0")}`;

  const question = pick(raw, ["question", "question_text", "question text", "text"]) ?? "";

  const concept = pick(raw, ["concept", "concept covered", "concept_covered", "conceptCovered"]);

  const pageRaw = pick(raw, ["page", "page number", "page_number", "pageNumber"]);
  const page =
    pageRaw === undefined || pageRaw === null || pageRaw === ""
      ? null
      : Number(pageRaw);

  return {
    question_id: String(questionId),
    question: String(question),
    concept: concept != null ? String(concept) : null,
    page: Number.isFinite(page) ? page : null,
  };
}

// base64 adds ~33%, and Lambda's request limit is 6 MB
const MAX_PDF_BYTES = 4 * 1024 * 1024;

function readAsBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",")[1]);
    reader.onerror = () => reject(new Error("Could not read the PDF file."));
    reader.readAsDataURL(file);
  });
}

export async function uploadPdf(file) {
  if (!file) {
    throw new Error("No PDF file selected.");
  }
  if (file.size > MAX_PDF_BYTES) {
    throw new Error("PDF is too large (limit is 4 MB). Try a shorter file.");
  }

  const data = await callApi("POST", "/uploadpdf", { pdf_base64: await readAsBase64(file) });

  if (!data.document_id || !Array.isArray(data.questions)) {
    throw new Error("Unexpected response from upload endpoint.");
  }

  return {
    document_id: String(data.document_id),
    questions: data.questions.map(normalizeQuestion),
  };
}
