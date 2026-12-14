import { rejectWorkspaceSession } from "@/lib/server/workspace-session";
import { NextRequest } from "next/server";
import { discoveryGateway } from "@/lib/server/discovery";

export function POST(request: NextRequest) {
  const rejected = rejectWorkspaceSession(request);
  if (rejected) return rejected;
  return discoveryGateway(request, "discovery/execute");
}
