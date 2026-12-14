"use strict";

const express = require("express");
const pino = require("pino");
const qrcode = require("qrcode-terminal");
const {
  default: makeWASocket,
  useMultiFileAuthState,
  DisconnectReason,
  fetchLatestBaileysVersion,
  getContentType,
  normalizeMessageContent,
} = require("@whiskeysockets/baileys");

const PORT = process.env.PORT || 4001;
const INTERNAL_SECRET = process.env.INTERNAL_SECRET;
const GROUP_JID = process.env.GROUP_JID || "";
const WEB_ORIGIN = process.env.WEB_ORIGIN || "http://localhost:3000";
const DONATION_FORM_URL = `${WEB_ORIGIN}/donate`;
// Who to talk to for help (EPIC 13). Digits in international format, e.g. 6591234567.
const HELP_WHATSAPP = (process.env.HELP_WHATSAPP || "").replace(/[^0-9]/g, "");

if (!INTERNAL_SECRET) {
  console.error("INTERNAL_SECRET is not set. Refusing to start.");
  process.exit(1);
}

const logger = pino({ level: process.env.LOG_LEVEL || "silent" });

// The welcome menus from the Figma flow, one per role. Baileys cannot send
// reliable buttons, so people reply with a number and get a link to the right
// page of the web app. The role comes from the backend (whois), by phone number.
const MENUS = {
  social_worker: [
    { key: "1", label: "Find specific furniture", path: "/cases/new", intro: "Tell us what the household needs and we will recommend furniture:" },
    { key: "2", label: "Check status", path: "/workspace", intro: "Here are your cases and requests:" },
    { key: "3", label: "View all furniture", path: "/furniture", intro: "Here is all the furniture available right now:" },
    { key: "4", label: "Get help", path: null, intro: null },
  ],
  donor: [
    { key: "1", label: "Donate furniture", path: "/donate", intro: "Thanks for wanting to donate! Fill in this short form to list your item:" },
    { key: "2", label: "Track my donations", path: "/donor", intro: "Here is the status of your donations:" },
    { key: "3", label: "View all furniture", path: "/furniture", intro: "Here is all the furniture available right now:" },
    { key: "4", label: "Get help", path: null, intro: null },
  ],
  // Someone the platform doesn't know yet.
  guest: [
    { key: "1", label: "Donate furniture", path: "/donate", intro: "Thanks for wanting to donate! Fill in this short form to list your item:" },
    { key: "2", label: "Track my donations", path: "/donor", intro: "Here is the status of your donations:" },
    { key: "3", label: "Find furniture for a household (social workers)", path: "/cases/new", intro: "Tell us what the household needs and we will recommend furniture:" },
    { key: "4", label: "Check my requests (social workers)", path: "/workspace", intro: "Here are your cases and requests:" },
    { key: "5", label: "View all furniture", path: "/furniture", intro: "Here is all the furniture available right now:" },
    { key: "6", label: "Get help", path: null, intro: null },
  ],
};

const DONATION_KEYWORDS = [
  "donate",
  "donation",
  "give away",
  "giving away",
  "sofa",
  "furniture",
  "couch",
  "table",
  "chair",
  "wardrobe",
  "bed frame",
];

function menuText(person) {
  const menu = MENUS[person.role] || MENUS.guest;
  const greeting = person.name ? `Hi ${person.name}! 👋` : "Hi there! 👋";
  return [
    `${greeting} Welcome to Refurbish!`,
    "We help connect donated furniture with families and community organisations in need.",
    "",
    "What would you like to do? Reply with a number:",
    ...menu.map((option) => `${option.key}. ${option.label}`),
  ].join("\n");
}

function helpText() {
  const lines = ["Need a hand? We are happy to help."];
  if (HELP_WHATSAPP) lines.push("", `Chat with our team: https://wa.me/${HELP_WHATSAPP}`);
  lines.push("", `Or visit ${WEB_ORIGIN}/help`);
  return lines.join("\n");
}

// The reply to one direct message from `person` ({ role, name }), or null to stay quiet.
function replyTo(text, person = { role: null, name: null }) {
  const trimmed = text.trim();
  const menu = MENUS[person.role] || MENUS.guest;
  const option = menu.find((candidate) => candidate.key === trimmed);
  if (option) {
    if (!option.path) return helpText();
    return `${option.intro}\n${WEB_ORIGIN}${option.path}\n\nReply "menu" any time to see the options again.`;
  }
  const lower = trimmed.toLowerCase();
  // A social worker saying "sofa" is looking for one, not giving one away.
  if (person.role !== "social_worker" && DONATION_KEYWORDS.some((keyword) => lower.includes(keyword))) {
    return (
      "Thanks for wanting to donate furniture!\n\n" +
      "Please fill in this short form to list your item:\n" +
      `${DONATION_FORM_URL}\n\n` +
      (person.role
        ? ""
        : "You'll be asked to create a free account first (so we can reach you about pickup), then ") +
      (person.role ? "Describe" : "describe") +
      " the item and add photos. Our team reviews every listing before it goes live.\n\n" +
      'Reply "menu" to see everything else we can help with.'
    );
  }
  if (/\bhelp\b/.test(lower)) return helpText();
  // Anything else (hi, hello, menu, ...) gets the welcome menu.
  return menuText(person);
}

// Who is messaging, from the backend (GET /api/internal/whois). Cached for 10
// minutes per number; a backend that is down or not configured means "guest".
const BACKEND_URL = (process.env.BACKEND_URL || "http://localhost:5000").replace(/\/$/, "");
const WHOIS_TTL_MS = 10 * 60 * 1000;
const whoisCache = new Map();

async function whois(phone) {
  const guest = { role: null, name: null };
  if (!phone) return guest;
  const cached = whoisCache.get(phone);
  if (cached && Date.now() - cached.at < WHOIS_TTL_MS) return cached.person;
  try {
    // POST so the number stays out of URLs and access logs.
    const response = await fetch(`${BACKEND_URL}/api/internal/whois`, {
      method: "POST",
      headers: { "X-Internal-Secret": INTERNAL_SECRET, "Content-Type": "application/json" },
      body: JSON.stringify({ phone }),
      signal: AbortSignal.timeout(5000),
    });
    if (!response.ok) throw new Error(`whois ${response.status}`);
    const person = await response.json();
    whoisCache.set(phone, { at: Date.now(), person });
    return person;
  } catch (err) {
    console.error("Could not look up the sender; using the guest menu.", err.message);
    return guest;
  }
}

let sock = null;
let connected = false; // true only while WhatsApp reports the connection open

// WhatsApp refuses clients reporting an old web version (close code 405).
// The version built into Baileys goes stale, so ask for the current one on
// every (re)connect and fall back to the built-in one if that fails.
async function whatsappVersion() {
  try {
    const { version } = await fetchLatestBaileysVersion();
    return version;
  } catch (err) {
    console.error("Could not fetch the current WhatsApp version; using the built-in one.", err.message);
    return undefined;
  }
}

// Wait longer after each failed attempt (2 s, 4 s, … up to 5 min) so a
// connection that keeps failing never hammers WhatsApp. Reset once open.
const MAX_RETRY_DELAY_MS = 5 * 60 * 1000;
let retryDelayMs = 0;
let reconnectTimer = null;

function scheduleReconnect() {
  if (reconnectTimer) return;
  retryDelayMs = Math.min(retryDelayMs ? retryDelayMs * 2 : 2000, MAX_RETRY_DELAY_MS);
  console.log(`Reconnecting in ${retryDelayMs / 1000} s.`);
  reconnectTimer = setTimeout(() => {
    reconnectTimer = null;
    startSocket().catch((err) => {
      console.error("Reconnect failed:", err.message);
      scheduleReconnect();
    });
  }, retryDelayMs);
}

async function startSocket() {
  const { state, saveCreds } = await useMultiFileAuthState("auth_state");
  const version = await whatsappVersion();
  if (version) console.log(`Connecting as WhatsApp ${version.join(".")}.`);

  sock = makeWASocket({
    auth: state,
    logger,
    printQRInTerminal: false,
    ...(version ? { version } : {}),
  });

  sock.ev.on("creds.update", saveCreds);

  sock.ev.on("connection.update", (update) => {
    const { connection, lastDisconnect, qr } = update;

    if (qr) {
      console.log("Scan this QR code with the bot's WhatsApp number:");
      qrcode.generate(qr, { small: true });
    }

    if (connection === "close") {
      connected = false;
      const statusCode = lastDisconnect?.error?.output?.statusCode;
      const shouldReconnect = statusCode !== DisconnectReason.loggedOut;

      console.log("Connection closed.", { statusCode, shouldReconnect });

      if (shouldReconnect) {
        scheduleReconnect();
      } else {
        console.error("Logged out. Delete auth_state/ and restart to re-link.");
      }
    } else if (connection === "open") {
      connected = true;
      retryDelayMs = 0;
      console.log("WhatsApp connection open.");
    }
  });

  sock.ev.on("messages.upsert", async ({ messages, type }) => {
    if (type !== "notify") return;

    for (const message of messages) {
      const remoteJid = message.key.remoteJid || "";
      // One line per incoming message so "no reply" can be told apart from
      // "never arrived". Sender shown as the last 4 digits only; text not logged.
      const who = `…${remoteJid.split("@")[0].slice(-4)}@${remoteJid.split("@")[1] || "?"}`;
      const skip = (reason) => console.log(`[in] ${who} skipped: ${reason}`);

      if (message.key.fromMe) { skip("sent from this account"); continue; }
      if (remoteJid.endsWith("@g.us")) continue; // group chatter: ignored silently
      if (remoteJid === "status@broadcast") continue;

      // Unwraps disappearing-message and view-once envelopes.
      const content = normalizeMessageContent(message.message);
      if (!content) { skip("no content (WhatsApp may still be setting up encryption; send again)"); continue; }

      const text = content.conversation || content.extendedTextMessage?.text || "";
      if (!text) { skip(`not text (${getContentType(content)})`); continue; }

      // The sender's number: from the chat id, or senderPn when WhatsApp
      // addresses the chat by a private "@lid" id instead.
      const phoneJid = remoteJid.endsWith("@s.whatsapp.net") ? remoteJid : message.key.senderPn || "";
      const phone = phoneJid.split("@")[0].split(":")[0].replace(/[^0-9]/g, "");
      const known = await whois(phone);
      // Unknown senders are still greeted by their WhatsApp display name.
      const person = { ...known, name: known.name || (message.pushName || "").trim() || null };

      const reply = replyTo(text, person);
      if (!reply) { skip("no reply for this text"); continue; }

      try {
        await sock.sendMessage(remoteJid, { text: reply });
        const why = known.role ? "" : phone ? ", number not on a profile" : ", WhatsApp hid the number";
        console.log(`[in] ${who} replied (${known.role || "guest"}${why})`);
      } catch (err) {
        console.error(`[in] ${who} failed to send reply`, err);
      }
    }
  });
}

function requireInternalSecret(req, res, next) {
  if (req.header("X-Internal-Secret") !== INTERNAL_SECRET) {
    return res.status(401).json({ error: "unauthorized" });
  }
  next();
}

const app = express();
app.use(express.json());

app.get("/health", (_req, res) => {
  res.json({ status: "ok", connected });
});

// Run this once after scanning the QR code to find the JID for GROUP_JID.
app.get("/internal/groups", requireInternalSecret, async (_req, res) => {
  if (!sock) return res.status(503).json({ error: "not connected yet" });

  try {
    const groups = await sock.groupFetchAllParticipating();
    const list = Object.values(groups).map((group) => ({
      jid: group.id,
      subject: group.subject,
    }));
    res.json(list);
  } catch (err) {
    console.error("Failed to fetch groups", err);
    res.status(500).json({ error: "failed to fetch groups" });
  }
});

// One message to one person: the backend's notifications job (backend/app/notifications.py).
// Body: { to: "6591234567", text: "...", image?: "https://..." }. With an image,
// the text becomes its caption; if the image can't be fetched the text is
// still sent on its own.
app.post("/internal/send", requireInternalSecret, async (req, res) => {
  if (!sock) return res.status(503).json({ error: "not connected yet" });

  const { to, text, image } = req.body || {};
  const digits = String(to || "").replace(/[^0-9]/g, "");
  if (digits.length < 8 || digits.length > 15 || !text) {
    return res.status(400).json({ error: "to (8-15 digits) and text are required" });
  }
  const started = Date.now();
  const out = (result) => console.log(`[out] …${digits.slice(-4)} ${result} (${Date.now() - started} ms)`);

  try {
    // A number that isn't on WhatsApp will never receive anything: say so
    // (404) so the backend stops retrying it.
    const [found] = (await sock.onWhatsApp(digits)) || [];
    if (!found?.exists) {
      out("skipped: not on WhatsApp");
      return res.status(404).json({ error: "not_on_whatsapp" });
    }
    const jid = found.jid;

    if (typeof image === "string" && image.startsWith("https://")) {
      try {
        await sock.sendMessage(jid, { image: { url: image }, caption: String(text) });
        out("sent with photo");
        return res.json({ status: "sent", withImage: true });
      } catch (err) {
        console.error("Could not send the photo; sending the text alone.", err.message);
      }
    }
    await sock.sendMessage(jid, { text: String(text) });
    out("sent");
    res.json({ status: "sent" });
  } catch (err) {
    out(`failed: ${err.message}`);
    res.status(502).json({ error: "failed to send whatsapp message" });
  }
});

app.post("/internal/announce", requireInternalSecret, async (req, res) => {
  if (!sock) return res.status(503).json({ error: "not connected yet" });
  if (!GROUP_JID) return res.status(500).json({ error: "GROUP_JID is not configured" });

  const { title, category, condition, neighbourhood, url } = req.body || {};
  if (!title || !url) {
    return res.status(400).json({ error: "title and url are required" });
  }

  const lines = ["New furniture listing just went live!", "", title];
  if (category) lines.push(`Category: ${category}`);
  if (condition) lines.push(`Condition: ${condition}`);
  if (neighbourhood) lines.push(`Neighbourhood: ${neighbourhood}`);
  lines.push("", url);

  try {
    await sock.sendMessage(GROUP_JID, { text: lines.join("\n") });
    res.json({ status: "sent" });
  } catch (err) {
    console.error("Failed to post announcement", err);
    res.status(502).json({ error: "failed to send whatsapp message" });
  }
});

// Localhost only by default: the backend reaches the bot on the same machine or
// through an SSH tunnel. Set HOST=0.0.0.0 only behind HTTPS and a firewall.
const HOST = process.env.HOST || "127.0.0.1";
app.listen(PORT, HOST, () => {
  console.log(`WhatsApp bot internal API listening on ${HOST}:${PORT}`);
});

startSocket().catch((err) => {
  console.error("Failed to start WhatsApp socket", err);
  process.exit(1);
});
