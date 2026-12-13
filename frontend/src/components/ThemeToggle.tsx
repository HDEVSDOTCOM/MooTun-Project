import { setThemePreference, useThemePreference, type ThemePreference } from "../theme";
import { Segmented } from "./ui";

const options: { value: ThemePreference; label: string }[] = [
  { value: "system", label: "ระบบ" },
  { value: "light", label: "สว่าง" },
  { value: "dark", label: "มืด" },
];

export function ThemeToggle() {
  const preference = useThemePreference();
  return <Segmented label="ธีม" options={options} value={preference} onChange={setThemePreference} />;
}
