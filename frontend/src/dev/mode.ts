// Read once so in-app navigation keeps the fixture session even as links change the query.
export const previewMode = import.meta.env.DEV && typeof window !== "undefined"
  && new URLSearchParams(window.location.search).get("preview") === "1";
