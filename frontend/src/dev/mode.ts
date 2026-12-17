// Read once so in-app navigation keeps the fixture session even as links change the query.
export type PreviewScenario = "empty" | "new" | "full" | "worst";

const params = import.meta.env.DEV && typeof window !== "undefined"
  ? new URLSearchParams(window.location.search) : null;
export const previewMode = params?.get("preview") === "1";
// &sheet=new|pending|active|error picks the Google Sheets card's state in Settings.
export const previewSheet = previewMode ? params?.get("sheet") ?? "" : "";
const scenario = previewMode ? params?.get("scenario") : null;
export const previewScenario: PreviewScenario = scenario === "empty" || scenario === "new" || scenario === "worst" ? scenario : "full";
