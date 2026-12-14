import { useDataVersion } from "./data_version";
import type { AccountKind, Accounts, TransactionItem } from "./api";
import { useMe } from "./session";

export const ACCOUNTS_PATH = "/api/me/accounts";
export const MAIN_ACCOUNT_NAME = "บัญชีหลัก";
export const ACCOUNT_KINDS: Record<AccountKind, string> = {
  cash: "เงินสด", savings: "เงินเก็บ", debt: "หนี้", other: "อื่น ๆ",
};

export function useAccounts(enabled = true) {
  return useMe<Accounts>(enabled ? ACCOUNTS_PATH : null, useDataVersion());
}

export function useAccountChoices() {
  return useMe<Accounts>(ACCOUNTS_PATH);
}

export function transactionAccountRoute(item: TransactionItem, accounts: Accounts | null): string {
  const name = (id: number | null | undefined) => accounts?.items?.find((row) => row.id === id)?.name;
  if (item.transaction_type === "transfer") {
    const source = item.account_id == null ? MAIN_ACCOUNT_NAME : name(item.account_id) ?? "บัญชีต้นทาง";
    return `${source} → ${name(item.to_account_id) ?? "บัญชีปลายทาง"}`;
  }
  return item.account_id == null ? "" : name(item.account_id) ?? "";
}

export function transferAccountError(
  source: number | null, destination: number | null | undefined, accounts: Accounts | null,
): string | null {
  if (destination === undefined) return "กรุณาเลือกบัญชีปลายทาง";
  const main = accounts?.items?.find((row) => row.is_main)?.id ?? null;
  return (source ?? main) === (destination ?? main) ? "กรุณาเลือกบัญชีต้นทางและปลายทางคนละบัญชี" : null;
}
