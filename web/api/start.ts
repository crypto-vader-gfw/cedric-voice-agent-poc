// Vercel serverless function: starts a Pipecat Cloud session for one visitor.
// The Pipecat Cloud key stays here (server side); the page only gets a room URL and token.
import type { VercelRequest, VercelResponse } from "@vercel/node";

const AGENT = process.env.PIPECAT_AGENT_NAME ?? "cedric-voice-agent";

export default async function handler(req: VercelRequest, res: VercelResponse) {
  if (req.method !== "POST") {
    res.status(405).json({ error: "POST only" });
    return;
  }
  const key = process.env.PIPECAT_CLOUD_API_KEY;
  if (!key) {
    res.status(500).json({ error: "server not configured" });
    return;
  }
  const r = await fetch(`https://api.pipecat.daily.co/v1/public/${AGENT}/start`, {
    method: "POST",
    headers: { Authorization: `Bearer ${key}`, "Content-Type": "application/json" },
    body: JSON.stringify({
      createDailyRoom: true,
      // Room expires shortly after the bot's own 10-minute call limit.
      dailyRoomProperties: { exp: Math.floor(Date.now() / 1000) + 12 * 60, eject_at_room_exp: true },
      body: {},
    }),
  });
  const text = await r.text();
  if (!r.ok) {
    // 429 = all agents busy (max-agents reached): the page tells the visitor to retry.
    res.status(r.status === 429 ? 429 : 502).json({ error: r.status === 429 ? "busy" : "start failed", status: r.status });
    return;
  }
  res.status(200).setHeader("Cache-Control", "no-store").send(text);
}
