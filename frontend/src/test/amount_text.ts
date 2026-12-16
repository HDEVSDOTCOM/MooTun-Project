/** Matches one whole Amount by its text: the baht and the smaller satang are separate elements. */
export const amountText = (text: string) => (_: string, node: Element | null): boolean =>
  node !== null && node.classList.contains("tabular-nums") && node.classList.contains("font-bold")
  && node.textContent === text;
