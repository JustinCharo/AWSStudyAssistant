// API base URL comes from config.json, which infra/deploy.py writes after each deploy
let configPromise;

async function apiBaseUrl() {
  configPromise ??= fetch("config.json", { cache: "no-store" })
    .then((r) => (r.ok ? r.json() : {}))
    .catch(() => ({}));
  const { apiBaseUrl: url } = await configPromise;
  if (!url) {
    throw new Error("API is not configured. Run infra/deploy.py to write frontend/config.json.");
  }
  return url.replace(/\/+$/, "");
}

export async function callApi(method, path, body) {
  const response = await fetch((await apiBaseUrl()) + path, {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  const text = await response.text();
  let data;
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    throw new Error(`Server returned a non-JSON response (${response.status}).`);
  }
  if (!response.ok) {
    if (response.status === 504) {
      throw new Error("The server took too long (over 29 s). Try a shorter PDF.");
    }
    throw new Error(data.error || data.message || `Request failed (${response.status}).`);
  }
  return data;
}
