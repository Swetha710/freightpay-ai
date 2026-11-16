const apiBase = (import.meta.env.VITE_API_BASE_URL || "/api").replace(/\/+$/, "");

export function headers(): Record<string, string> {
  const token = sessionStorage.getItem("freightpay_token");
  return {
    "X-Demo-Role": sessionStorage.getItem("freightpay_role") || "ANALYST",
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  };
}
export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
    public detail: unknown,
  ) {
    super(message);
  }
}
export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const requestHeaders = new Headers(init.headers);
  Object.entries(headers()).forEach(([key, value]) =>
    requestHeaders.set(key, value),
  );
  if (!(init.body instanceof FormData))
    requestHeaders.set("Content-Type", "application/json");
  const response = await fetch(apiBase + path, {
    ...init,
    headers: requestHeaders,
  });
  if (!response.ok) {
    const body = await response
      .json()
      .catch(() => ({ detail: "Service unavailable" }));
    throw new ApiError(
      typeof body.detail === "string"
        ? body.detail
        : body.detail?.message || JSON.stringify(body.detail),
      response.status,
      body.detail,
    );
  }
  return response.json();
}
export async function pdf(path: string): Promise<Blob> {
  const response = await fetch(apiBase + path, { headers: headers() });
  if (!response.ok) throw new Error("Could not load PDF");
  return response.blob();
}
export function money(minor: number | null | undefined, currency = "USD") {
  if (minor == null) return "—";
  try {
    return new Intl.NumberFormat("en-US", {
      style: "currency",
      currency,
    }).format(minor / 100);
  } catch {
    return currency + " " + (minor / 100).toFixed(2);
  }
}
export function decimalCents(value: string) {
  if (!/^\d+(?:\.\d{1,2})?$/.test(value))
    throw new Error("Enter a positive amount with at most two decimal places");
  const [whole, fraction = ""] = value.split(".");
  return Number(whole) * 100 + Number(fraction.padEnd(2, "0"));
}
export const date = (value: string) =>
  new Date(value).toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
export const label = (value: string | null | undefined) =>
  value
    ? value
        .toLowerCase()
        .replaceAll("_", " ")
        .replace(/^./, (c) => c.toUpperCase())
    : "Awaiting decision";

export async function download(
  path: string,
  name: string,
  init: RequestInit = {},
) {
  const requestHeaders = new Headers(init.headers);
  Object.entries(headers()).forEach(([key, value]) =>
    requestHeaders.set(key, value),
  );
  if (init.body) requestHeaders.set("Content-Type", "application/json");
  const response = await fetch(apiBase + path, {
    ...init,
    headers: requestHeaders,
  });
  if (!response.ok) {
    const body = await response
      .json()
      .catch(() => ({ detail: "Download unavailable" }));
    throw new Error(
      typeof body.detail === "string"
        ? body.detail
        : JSON.stringify(body.detail),
    );
  }
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
