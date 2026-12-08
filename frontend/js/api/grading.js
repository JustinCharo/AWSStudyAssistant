import { callApi } from "../config.js";

// grades each answer with its own POST /answer call, in parallel
export async function submitAnswers(payload) {
  if (!payload || !payload.document_id || !Array.isArray(payload.answers)) {
    throw new Error("Invalid grading request payload.");
  }

  const results = await Promise.all(
    payload.answers.map(async ({ question_id, answer }) => {
      try {
        return await callApi("POST", "/answer", {
          document_id: payload.document_id,
          question_id,
          student_answer: answer,
        });
      } catch (err) {
        return { question_id, score: null, error: err instanceof Error ? err.message : String(err) };
      }
    })
  );

  const graded = results.filter((r) => r.score != null);
  if (!graded.length) {
    throw new Error(results[0]?.error || "Grading failed.");
  }

  return {
    overall_score: graded.reduce((sum, r) => sum + Number(r.score), 0),
    max_score: graded.length * 10,
    results,
  };
}
