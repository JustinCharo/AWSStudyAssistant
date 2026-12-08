// API base URL from deploy.py (also in api_url.txt)
export const API_BASE_URL = "https://3nqxgl65qf.execute-api.us-east-2.amazonaws.com/prod";

export const API_PLACEHOLDER = "YOUR_API_BASE_URL_HERE";

export function apiUrl(path) {
  if (!API_BASE_URL || API_BASE_URL === API_PLACEHOLDER) {
    throw new Error("API is not configured. Set API_BASE_URL in js/config.js.");
  }
  return API_BASE_URL.replace(/\/+$/, "") + path;
}

export async function callApi(method, path, body) {
  const response = await fetch(apiUrl(path), {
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
