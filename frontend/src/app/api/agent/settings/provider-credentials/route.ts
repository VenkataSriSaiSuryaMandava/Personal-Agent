import { rejectWorkspaceSession } from "@/lib/server/workspace-session";
import { settingsGateway } from "@/lib/server/settings";
import type { NextRequest } from "next/server";

export function POST(request: NextRequest) {
  return rejectWorkspaceSession(request) ?? settingsGateway(request, "providerCredentials");
}
