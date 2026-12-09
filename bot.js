const fs = require('fs');
const os = require('os');
const path = require('path');
const { execFileSync } = require('child_process');
const Database = require('better-sqlite3');
const qrcode = require('qrcode-terminal');
const { Client, LocalAuth } = require('whatsapp-web.js');

console.log('🚀 Starting WhatsApp bridge...');

const TARGET_GROUP_NAME = 'finance AI test';
const BOT_PREFIX = '🤖 ';
const BALANCES_FILE = path.join(os.homedir(), 'finance-agent', 'balances.json');
const METALS_FILE = path.join(os.homedir(), 'finance-agent', 'metals.json');
const PHYSICAL_CASH_FILE = path.join(os.homedir(), 'finance-agent', 'physical_cash.json');
const DB_PATH = path.join(os.homedir(), 'finance-agent', 'finance.db');
const OLLAMA_URL = 'http://localhost:11434/api/chat';
const OLLAMA_MODEL = 'qwen3:8b';

const processedIds = new Set();
const chatHistory = [];
const MAX_HISTORY_MESSAGES = 8;
let busySince = 0;
let cachedUsdInr = { rate: 92.59, fetchedAt: 0 };

function loadPhysicalCash() {
  if (!fs.existsSync(PHYSICAL_CASH_FILE)) {
    return { usd: 0, inr: 0, updated_at: '' };
  }
  try {
    const data = JSON.parse(fs.readFileSync(PHYSICAL_CASH_FILE, 'utf8'));
    return {
      usd: Number(data.usd || 0),
      inr: Number(data.inr || 0),
      updated_at: data.updated_at || ''
    };
  } catch (_) {
    return { usd: 0, inr: 0, updated_at: '' };
  }
}

function savePhysicalCash(data) {
  const payload = {
    usd: Math.max(0, Number(data.usd || 0)),
    inr: Math.max(0, Number(data.inr || 0)),
    updated_at: new Date().toISOString()
  };
  fs.writeFileSync(PHYSICAL_CASH_FILE, JSON.stringify(payload, null, 2));
  return payload;
}

function parseScaledAmount(numStr, unitStr) {
  let val = parseFloat(numStr.replace(/,/g, ''));
  if (Number.isNaN(val)) return NaN;
  const u = (unitStr || '').toLowerCase();
  if (u.startsWith('cr')) val *= 10000000;
  else if (u.startsWith('lac') || u.startsWith('lakh')) val *= 100000;
  else if (u === 'k') val *= 1000;
  return val;
}

function tryHandlePhysicalCashCommand(query) {
  const q = query.trim();
  if (/\?|\b(how much|what is|what's|show|tell|check|balance|worth|total)\b/i.test(q)) return null;
  if (!/\b(physical\s*cash|cash\s*on\s*hand|cash)\b/i.test(q)) return null;

  const numUnit = '([\\d,]+(?:\\.\\d+)?)\\s*(crores?|cr|lakhs?|lacs?|k)?';
  const usdRe = new RegExp(`(?:\\$\\s*${numUnit}|${numUnit}\\s*(?:us\\s*)?(?:usd|dollars?)|(?:usd|dollars?)\\s*(?:to|is|=|:)?\\s*${numUnit})\\b`, 'i');
  const inrRe = new RegExp(`(?:₹\\s*${numUnit}|${numUnit}\\s*(?:indian\\s*)?(?:inr|rupees?|rs\\.?)|(?:inr|rupees?|rs\\.?)\\s*(?:to|is|=|:)?\\s*${numUnit})\\b`, 'i');

  const usdMatch = q.match(usdRe);
  const inrMatch = q.match(inrRe);
  if (!usdMatch && !inrMatch) return null;

  const isAdd = /\b(add|plus|\+|received|got)\b/i.test(q);
  const isSub = /\b(subtract|remove|deduct|spend|spent|minus|-)\b/i.test(q);

  const current = loadPhysicalCash();
  const changes = [];

  if (usdMatch) {
    const rawNum = usdMatch[1] || usdMatch[3] || usdMatch[5];
    const rawUnit = usdMatch[2] || usdMatch[4] || usdMatch[6];
    const amt = parseScaledAmount(rawNum, rawUnit);
    if (!Number.isNaN(amt)) {
      current.usd = isAdd ? current.usd + amt : isSub ? current.usd - amt : amt;
      changes.push(`USD: $${Math.max(0, current.usd).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`);
    }
  }

  if (inrMatch) {
    const rawNum = inrMatch[1] || inrMatch[3] || inrMatch[5];
    const rawUnit = inrMatch[2] || inrMatch[4] || inrMatch[6];
    const amt = parseScaledAmount(rawNum, rawUnit);
    if (!Number.isNaN(amt)) {
      current.inr = isAdd ? current.inr + amt : isSub ? current.inr - amt : amt;
      changes.push(`INR: ₹${Math.max(0, current.inr).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`);
    }
  }

  if (changes.length === 0) return null;
  const saved = savePhysicalCash(current);
  console.log('💾 Saved physical_cash.json:', JSON.stringify(saved));
  return `Updated physical cash -> ${changes.join(' | ')} (Total held: $${saved.usd.toFixed(2)} USD & ₹${saved.inr.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} INR).`;
}

function transcribeAudioBase64(base64Data) {
  const stamp = `${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;
  const oggPath = path.join(os.tmpdir(), `wa_voice_${stamp}.ogg`);
  const pyBin = path.join(os.homedir(), 'finance-agent', 'venv', 'bin', 'python');
  const pyCode = [
    'import sys, av, numpy as np',
    'from faster_whisper import WhisperModel',
    'container = av.open(sys.argv[1])',
    "resampler = av.AudioResampler(format='fltp', layout='mono', rate=16000)",
    'chunks = []',
    'for frame in container.decode(audio=0):',
    '    for f in resampler.resample(frame):',
    '        chunks.append(f.to_ndarray().reshape(-1))',
    'audio = np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)',
    "m = WhisperModel('small.en', device='cpu', compute_type='int8')",
    "hint = 'Personal finance query: Ollama, Qwen, physical cash, net worth, 24K gold, silver, USD, INR, rupees, lakh, crore, Chase, Amex, Fidelity, Vanguard, IBKR, checking, savings, credit card, loan.'",
    'segs, _ = m.transcribe(audio, beam_size=5, initial_prompt=hint, vad_filter=True)',
    "print(' '.join(x.text.strip() for x in segs))"
  ].join('\n');
  try {
    fs.writeFileSync(oggPath, Buffer.from(base64Data, 'base64'));
    const out = execFileSync(pyBin, ['-c', pyCode, oggPath], {
      encoding: 'utf8',
      stdio: ['ignore', 'pipe', 'pipe']
    });
    return out.trim();
  } catch (err) {
    const detail = err.stderr ? err.stderr.toString().trim() : err.message;
    throw new Error(detail || err.message);
  } finally {
    try { fs.unlinkSync(oggPath); } catch (_) {}
  }
}

async function getUsdToInr() {
  if (Date.now() - cachedUsdInr.fetchedAt < 3600000) return cachedUsdInr.rate;
  try {
    const res = await fetch('https://open.er-api.com/v6/latest/USD', { signal: AbortSignal.timeout(4000) });
    const json = await res.json();
    if (json?.rates?.INR) {
      cachedUsdInr = { rate: Number(json.rates.INR), fetchedAt: Date.now() };
    }
  } catch (_) {}
  return cachedUsdInr.rate;
}

async function buildFinancialContext() {
  const usdInr = await getUsdToInr();
  const accounts = JSON.parse(fs.readFileSync(BALANCES_FILE, 'utf8'));
  const totalCash = accounts.cash.reduce((s, a) => s + a.balance, 0);
  const totalInv = accounts.investments.reduce((s, a) => s + a.balance, 0);
  const totalCc = accounts.credit_cards.reduce((s, a) => s + a.balance, 0);
  const totalLoans = accounts.loans.reduce((s, a) => s + a.balance, 0);

  const phys = loadPhysicalCash();
  const physInrAsUsd = phys.inr / usdInr;
  const totalPhysCashUsd = phys.usd + physInrAsUsd;

  let metals = {
    silver_kg: 0,
    gold_24k_grams: 0,
    silver_value_usd: 0,
    gold_value_usd: 0,
    total_metals_usd: 0,
    last_gold_oz_usd: 0,
    last_silver_oz_usd: 0
  };
  if (fs.existsSync(METALS_FILE)) {
    metals = { ...metals, ...JSON.parse(fs.readFileSync(METALS_FILE, 'utf8')) };
  }

  const silverUsd = Number(metals.silver_value_usd || 0);
  const goldUsd = Number(metals.gold_value_usd || 0);
  const totalMetals = Number(metals.total_metals_usd || 0);
  const netWorth = (totalCash + totalPhysCashUsd + totalInv + totalMetals) - (totalCc + totalLoans);

  let txLines = '  (No transactions found)';
  if (fs.existsSync(DB_PATH)) {
    const db = new Database(DB_PATH, { readonly: true, timeout: 15000 });
    const rows = db.prepare(`
      SELECT date, account_id, name, amount, category
      FROM transactions
      ORDER BY CASE WHEN account_id LIKE '%...%' THEN 0 ELSE 1 END, date DESC, rowid DESC
      LIMIT 35
    `).all();
    db.close();
    if (rows.length > 0) {
      txLines = rows
        .map(r => `  - ${r.date} | ${r.account_id} | ${r.name}: $${Number(r.amount).toFixed(2)} (${r.category})`)
        .join('\n');
    }
  }

  return `/no_think
You are the user's personal financial assistant replying via WhatsApp (running on ${OLLAMA_MODEL}).
RULES:
- If the user asks to set, update, add, or subtract physical cash (USD or INR) and it was not already saved, compute the new totals (converting lakh = 100,000 and crore = 10,000,000) and append [SAVE_CASH: usd=<number>, inr=<number>] at the very end of your reply. Never claim physical cash was updated without that tag.
- Answer immediately and concisely in plain text (no LaTeX, no long essays).
- Use the exact pre-calculated USD and INR figures below (exchange rate: 1 USD = ₹${usdInr.toFixed(2)} INR).

ACCOUNTS & ASSETS:
- Bank Cash ($${totalCash.toFixed(2)}): ${accounts.cash.map(a => `${a.institution} ${a.account}: $${a.balance.toFixed(2)}`).join(', ')}
- Physical Cash Total: $${totalPhysCashUsd.toFixed(2)} USD (₹${(totalPhysCashUsd * usdInr).toFixed(2)} INR)
  * Physical USD Slot: $${phys.usd.toFixed(2)} USD (₹${(phys.usd * usdInr).toFixed(2)} INR)
  * Physical INR Slot: ₹${phys.inr.toFixed(2)} INR ($${physInrAsUsd.toFixed(2)} USD)
- Investments ($${totalInv.toFixed(2)}): ${accounts.investments.map(a => `${a.institution} ${a.account}: $${a.balance.toFixed(2)}`).join(', ')}
- Precious Metals Total: $${totalMetals.toFixed(2)} (₹${(totalMetals * usdInr).toFixed(2)} INR)
  * 24K Gold: ${Number(metals.gold_24k_grams).toFixed(2)} grams = $${goldUsd.toFixed(2)} (₹${(goldUsd * usdInr).toFixed(2)} INR) at $${Number(metals.last_gold_oz_usd).toFixed(2)}/oz
  * Silver: ${Number(metals.silver_kg).toFixed(3)} kg = $${silverUsd.toFixed(2)} (₹${(silverUsd * usdInr).toFixed(2)} INR) at $${Number(metals.last_silver_oz_usd).toFixed(2)}/oz
- Credit Cards ($${totalCc.toFixed(2)}): ${accounts.credit_cards.map(a => `${a.institution} ${a.account}: $${a.balance.toFixed(2)}`).join(', ')}
- Loans ($${totalLoans.toFixed(2)}): ${accounts.loans.map(a => `${a.institution} ${a.account}: $${a.balance.toFixed(2)}`).join(', ')}
- Net Worth (including Physical Cash & Metals): $${netWorth.toFixed(2)} (₹${(netWorth * usdInr).toFixed(2)} INR)

RECENT TRANSACTIONS:
${txLines}
`;
}

console.log('🌐 Launching headless Chromium for WhatsApp Web...');
const client = new Client({
  authStrategy: new LocalAuth({ dataPath: path.join(__dirname, '.wwebjs_auth') }),
  puppeteer: {
    headless: true,
    args: ['--no-sandbox', '--disable-setuid-sandbox', '--disable-dev-shm-usage']
  }
});

client.on('loading_screen', (percent, message) => {
  console.log(`⏳ WhatsApp loading: ${percent}% (${message})`);
});

client.on('qr', (qr) => {
  console.log('\nScan this QR code in WhatsApp -> Settings -> Linked Devices -> Link a Device:\n');
  qrcode.generate(qr, { small: true });
});

client.on('authenticated', () => {
  console.log('🔐 Authenticated with WhatsApp Web.');
});

client.on('auth_failure', (msg) => {
  console.error('❌ Auth failure:', msg);
});

client.on('ready', () => {
  console.log(`✅ Connected (${OLLAMA_MODEL} + Whisper + Physical Cash)! Listening in "${TARGET_GROUP_NAME}".`);
});

client.on('disconnected', (reason) => {
  console.log('⚠️ WhatsApp disconnected:', reason, '— reinitializing...');
  client.initialize();
});

client.on('message_create', async (msg) => {
  try {
    const msgId = msg.id?._serialized;
    if (!msgId || processedIds.has(msgId)) return;
    processedIds.add(msgId);

    if (!msg.fromMe) return;

    const chat = await msg.getChat();
    if (!chat.isGroup || chat.name !== TARGET_GROUP_NAME) return;

    let userQuery = (msg.body || '').trim();
    if (userQuery.startsWith('🤖')) return;

    const isVoice = msg.hasMedia && (msg.type === 'ptt' || msg.type === 'audio');
    if (!userQuery && !isVoice) return;

    if (busySince && Date.now() - busySince < 135000) {
      console.log('⏳ Skipping overlapping message while previous query finishes.');
      return;
    }

    busySince = Date.now();

    if (isVoice) {
      console.log(`🎙️ Voice note received in "${TARGET_GROUP_NAME}" — transcribing...`);
      const media = await msg.downloadMedia();
      if (!media?.data) {
        console.log('⚠️ Could not download voice media.');
        return;
      }
      userQuery = transcribeAudioBase64(media.data);
      console.log(`📝 Transcribed: "${userQuery}"`);
      if (!userQuery) return;
    } else {
      console.log(`📩 Query in "${TARGET_GROUP_NAME}": ${userQuery}`);
    }

    if (userQuery.toLowerCase() === '!reset') {
      chatHistory.length = 0;
      const sent = await client.sendMessage(chat.id._serialized, `${BOT_PREFIX}Conversation memory cleared.`);
      if (sent?.id?._serialized) processedIds.add(sent.id._serialized);
      return;
    }

    const cashUpdateReply = tryHandlePhysicalCashCommand(userQuery);
    if (cashUpdateReply) {
      const prefix = isVoice ? `${BOT_PREFIX}🎙️ _"${userQuery}"_\n\n` : BOT_PREFIX;
      const sent = await client.sendMessage(chat.id._serialized, `${prefix}${cashUpdateReply}`);
      if (sent?.id?._serialized) processedIds.add(sent.id._serialized);
      console.log('✅ Updated physical cash & replied.');
      return;
    }

    const sysPrompt = await buildFinancialContext();
    const resp = await fetch(OLLAMA_URL, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      signal: AbortSignal.timeout(120000),
      body: JSON.stringify({
        model: OLLAMA_MODEL,
        messages: [
          { role: 'system', content: sysPrompt },
          ...chatHistory,
          { role: 'user', content: userQuery }
        ],
        stream: false,
        think: false,
        keep_alive: '30m',
        options: { num_ctx: 4096, num_predict: 512, temperature: 0.1 }
      })
    });

    const data = await resp.json();
    let reply = (data?.message?.content || 'No response received from Ollama.').replace(/<think>[\s\S]*?<\/think>/g, '').trim();
    const saveTag = reply.match(/\[SAVE_CASH:\s*usd\s*=\s*([\d.]+)\s*,\s*inr\s*=\s*([\d.]+)\s*\]/i);
    if (saveTag) {
      const saved = savePhysicalCash({ usd: parseFloat(saveTag[1]), inr: parseFloat(saveTag[2]) });
      console.log('💾 LLM saved physical_cash.json:', JSON.stringify(saved));
      reply = reply.replace(saveTag[0], '').trim();
    }

    chatHistory.push({ role: 'user', content: userQuery });
    chatHistory.push({ role: 'assistant', content: reply });
    while (chatHistory.length > MAX_HISTORY_MESSAGES) {
      chatHistory.shift();
    }

    const prefix = isVoice ? `${BOT_PREFIX}🎙️ _"${userQuery}"_\n\n` : BOT_PREFIX;
    const sent = await client.sendMessage(chat.id._serialized, `${prefix}${reply}`);
    if (sent?.id?._serialized) processedIds.add(sent.id._serialized);
    console.log('✅ Replied.');
  } catch (err) {
    console.error('⚠️ Handled bridge error:', err.message);
  } finally {
    busySince = 0;
  }
});

process.on('unhandledRejection', (err) => {
  console.error('⚠️ Unhandled rejection:', err?.message || err);
});

client.initialize();
