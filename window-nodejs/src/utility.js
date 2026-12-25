'use strict';

const { randomInt } = require('node:crypto');
const { EmbedBuilder } = require('discord.js');

const MAX_EXPRESSION_LENGTH = 160;
const MAX_TOKENS = 64;
const CACHE_TTL_MS = 15 * 60 * 1000;
const MAX_CACHE_ENTRIES = 100;

function formatNumber(value) {
  if (!Number.isFinite(value)) throw new Error('Hasil pengiraan tidak sah atau terlalu besar.');
  const rounded = Number(value.toPrecision(12));
  return Object.is(rounded, -0) ? '0' : String(rounded);
}

function tokenizeExpression(source) {
  if (typeof source !== 'string' || !source.trim() || source.length > MAX_EXPRESSION_LENGTH) throw new Error('Masukkan formula matematik yang sah (maksimum 160 aksara).');
  const input = source.trim();
  const pattern = /\s*(?:(\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?|([a-zA-Z]+)|(\*\*|[+\-*/%^(),]))/y;
  const tokens = [];
  let offset = 0;
  while (offset < input.length) {
    pattern.lastIndex = offset;
    const match = pattern.exec(input);
    if (!match) throw new Error('Formula mengandungi aksara atau operator yang tidak disokong.');
    const value = match[0].trim();
    if (value) tokens.push({ value, type: match[1] ? 'number' : match[2] ? 'name' : 'operator' });
    offset = pattern.lastIndex;
    if (tokens.length > 100) throw new Error('Formula terlalu panjang.');
  }
  return tokens;
}

const CALC_CONSTANTS = Object.freeze({ pi: Math.PI, e: Math.E, tau: Math.PI * 2 });
const CALC_ARITY = Object.freeze({
  sqrt: [1,1], abs: [1,1], sin: [1,1], cos: [1,1], tan: [1,1], asin: [1,1], acos: [1,1], atan: [1,1],
  sinh: [1,1], cosh: [1,1], tanh: [1,1], ln: [1,1], log: [1,2], log10: [1,1], exp: [1,1],
  floor: [1,1], ceil: [1,1], round: [1,1], factorial: [1,1], min: [2,8], max: [2,8],
  pow: [2,2], hypot: [2,8], deg: [1,1], rad: [1,1]
});
const CALC_FUNCTIONS = Object.freeze({
  sqrt: a => { if (a[0] < 0) throw new Error('sqrt() tidak menerima nombor negatif.'); return Math.sqrt(a[0]); },
  abs: a => Math.abs(a[0]), sin: a => Math.sin(a[0]), cos: a => Math.cos(a[0]), tan: a => Math.tan(a[0]),
  asin: a => Math.asin(a[0]), acos: a => Math.acos(a[0]), atan: a => Math.atan(a[0]),
  sinh: a => Math.sinh(a[0]), cosh: a => Math.cosh(a[0]), tanh: a => Math.tanh(a[0]),
  ln: a => Math.log(a[0]), log: a => a.length === 1 ? Math.log10(a[0]) : Math.log(a[0]) / Math.log(a[1]),
  log10: a => Math.log10(a[0]), exp: a => Math.exp(a[0]), floor: a => Math.floor(a[0]),
  ceil: a => Math.ceil(a[0]), round: a => a[0] < 0 ? -Math.floor(-a[0] + 0.5) : Math.floor(a[0] + 0.5),
  factorial: a => { const n = a[0]; if (!Number.isInteger(n) || n < 0 || n > 69) throw new Error('factorial() menerima integer 0 hingga 69 sahaja.'); let v = 1; for (let i = 2; i <= n; i += 1) v *= i; return v; },
  min: a => Math.min(...a), max: a => Math.max(...a), pow: a => a[0] ** a[1], hypot: a => Math.hypot(...a),
  deg: a => a[0] * 180 / Math.PI, rad: a => a[0] * Math.PI / 180
});

function evaluateExpression(source) {
  const tokens = tokenizeExpression(source);
  let index = 0;
  const peek = () => tokens[index] || null;
  const take = () => tokens[index++] || null;
  const expect = value => { const token = take(); if (!token || token.value !== value) throw new Error('Kurungan atau argumen formula tidak lengkap.'); };
  const valid = value => { if (!Number.isFinite(value) || Math.abs(value) > 1e100) throw new Error('Hasil pengiraan terlalu besar atau tidak sah.'); return value; };
  function parse(minimum = 0) {
    const token = take();
    if (!token) throw new Error('Formula tidak lengkap.');
    let left;
    if (token.type === 'number') left = Number(token.value);
    else if (token.value === '+' || token.value === '-') { const value = parse(3); left = token.value === '-' ? -value : value; }
    else if (token.value === '(') { left = parse(0); expect(')'); }
    else if (token.type === 'name') {
      const name = token.value.toLowerCase();
      if (peek()?.value === '(') {
        const fn = CALC_FUNCTIONS[name];
        if (!fn) throw new Error('Fungsi kalkulator tidak dikenali: ' + name + '().');
        take();
        const args = [];
        if (peek()?.value !== ')') {
          while (true) {
            args.push(parse(0));
            if (peek()?.value !== ',') break;
            take();
            if (args.length >= 8) throw new Error('Terlalu banyak argumen fungsi.');
          }
        }
        expect(')');
        const [minimumArgs, maximumArgs] = CALC_ARITY[name];
        if (args.length < minimumArgs || args.length > maximumArgs) throw new Error(name + '() memerlukan ' + minimumArgs + ' hingga ' + maximumArgs + ' argumen.');
        left = valid(fn(args));
      } else if (Object.hasOwn(CALC_CONSTANTS, name)) left = CALC_CONSTANTS[name];
      else throw new Error('Pemalar kalkulator tidak dikenali: ' + name + '.');
    } else throw new Error('Formula tidak bermula dengan nombor atau kurungan yang sah.');
    while (peek()?.type === 'operator') {
      const op = peek().value, prec = ({ '+': 1, '-': 1, '*': 2, '/': 2, '%': 2, '^': 4, '**': 4 })[op];
      if (prec === undefined || prec < minimum) break;
      take();
      const right = parse(prec + (op === '^' || op === '**' ? 0 : 1));
      if ((op === '/' || op === '%') && right === 0) throw new Error('Tidak boleh bahagi dengan sifar.');
      if ((op === '^' || op === '**') && Math.abs(right) > 100) throw new Error('Kuasa terlalu besar.');
      if (op === '+') left += right; else if (op === '-') left -= right; else if (op === '*') left *= right;
      else if (op === '/') left /= right; else if (op === '%') left %= right; else left **= right;
      left = valid(left);
    }
    return valid(left);
  }
  const result = parse(0);
  if (index !== tokens.length) throw new Error('Formula mengandungi operator atau argumen berlebihan.');
  return result;
}

const UNIT_TABLES = Object.freeze({
  length: Object.freeze({ mm: 0.001, cm: 0.01, m: 1, km: 1000, um: 0.000001, in: 0.0254, ft: 0.3048, yd: 0.9144, mi: 1609.344, nmi: 1852 }),
  mass: Object.freeze({ mg: 0.001, g: 1, kg: 1000, t: 1000000, oz: 28.349523125, lb: 453.59237, st: 6350.29318 }),
  speed: Object.freeze({ 'm/s': 1, 'km/h': 1 / 3.6, mph: 0.44704, knot: 0.5144444444444445, 'ft/s': 0.3048 }),
  volume: Object.freeze({ ml: 1, l: 1000, m3: 1000000, tsp: 4.92892159375, tbsp: 14.78676478125, cup: 236.5882365, pt: 473.176473, qt: 946.352946, gal: 3785.411784 }),
  area: Object.freeze({ mm2: 0.000001, cm2: 0.0001, m2: 1, km2: 1000000, ha: 10000, acre: 4046.8564224, ft2: 0.09290304 }),
  data: Object.freeze({ B: 1, KB: 1000, MB: 1e6, GB: 1e9, TB: 1e12, KiB: 1024, MiB: 1048576, GiB: 1073741824, TiB: 1099511627776 })
});

function convertUnit(category, amount, fromUnit, toUnit) {
  const value = Number(amount);
  if (!Number.isFinite(value)) throw new Error('Jumlah unit mesti nombor yang sah.');
  const from = String(fromUnit || '').trim(), to = String(toUnit || '').trim();
  if (category === 'temperature') {
    const source = from.toLowerCase(), target = to.toLowerCase();
    if (!['c', 'f', 'k'].includes(source) || !['c', 'f', 'k'].includes(target)) throw new Error('Suhu menggunakan unit C, F atau K.');
    const celsius = source === 'c' ? value : source === 'f' ? (value - 32) * 5 / 9 : value - 273.15;
    const result = target === 'c' ? celsius : target === 'f' ? celsius * 9 / 5 + 32 : celsius + 273.15;
    const kelvin = source === 'k' ? value : source === 'f' ? (value - 32) * 5 / 9 + 273.15 : value + 273.15;
    if (kelvin < 0) throw new Error('Suhu tidak boleh berada di bawah sifar mutlak.');
    return result;
  }
  const table = UNIT_TABLES[category];
  const fromKey = category === 'data' ? from : from.toLowerCase(), toKey = category === 'data' ? to : to.toLowerCase();
  if (!table || !Object.hasOwn(table, fromKey) || !Object.hasOwn(table, toKey)) throw new Error('Unit tidak sepadan dengan kategori yang dipilih.');
  const result = value * table[fromKey] / table[toKey];
  if (!Number.isFinite(result)) throw new Error('Hasil penukaran unit terlalu besar atau tidak sah.');
  return result;
}

function calculatePercentage(operation, percentage, amount) {
  const rate = Number(percentage);
  const value = Number(amount);
  if (!Number.isFinite(rate) || rate < 0 || rate > 1000000 || !Number.isFinite(value)) {
    throw new Error('Nilai peratus atau jumlah tidak sah.');
  }
  let result;
  if (operation === 'of') result = value * rate / 100;
  else if (operation === 'reverse') { if (rate === 0) throw new Error('Peratus sifar tidak boleh digunakan untuk mencari jumlah asas.'); result = value / (rate / 100); }
  else if (operation === 'increase') result = value * (1 + rate / 100);
  else if (operation === 'decrease') result = value * (1 - rate / 100);
  else throw new Error('Operasi peratus tidak dikenali.');
  if (!Number.isFinite(result)) throw new Error('Hasil peratus terlalu besar atau tidak sah.');
  return Number(result.toPrecision(12));
}

function calculateBmi(weightKg, heightCm) {
  const weight = Number(weightKg);
  const height = Number(heightCm) / 100;
  if (!Number.isFinite(weight) || !Number.isFinite(height) || weight <= 0 || weight > 500 || height < 0.3 || height > 3) {
    throw new Error('Berat mesti 0–500 kg dan tinggi 30–300 cm.');
  }
  const bmi = weight / (height * height);
  const category = bmi < 18.5 ? 'Kurang berat' : bmi < 25 ? 'Julat normal' : bmi < 30 ? 'Berlebihan berat' : 'Obesiti';
  return { bmi, category };
}

function healthyWeightRange(heightCm) { const h = Number(heightCm) / 100; if (!Number.isFinite(h) || h < 0.3 || h > 3) throw new Error('Tinggi mesti antara 30 hingga 300 cm.'); return { minimum: 18.5 * h * h, maximum: 24.9 * h * h }; }

function convertTime(timeZone, dateTime, now = new Date()) {
  const zone = String(timeZone || '').trim();
  if (!zone || zone.length > 64) throw new Error('Masukkan zon masa IANA, contoh Asia/Kuala_Lumpur.');
  let instant = now;
  if (dateTime) {
    const input = String(dateTime).trim();
    if (!/(?:Z|[+-]\d{2}:\d{2})$/i.test(input)) {
      throw new Error('Datetime mesti mempunyai UTC offset, contoh 2026-12-25T18:30:00+08:00.');
    }
    instant = new Date(input);
    if (!Number.isFinite(instant.getTime())) throw new Error('Format datetime tidak sah.');
  }
  let formatted;
  try {
    formatted = new Intl.DateTimeFormat('en-GB', { timeZone: zone, dateStyle: 'full', timeStyle: 'long' }).format(instant);
  } catch {
    throw new Error('Zon masa IANA tidak dikenali.');
  }
  return { formatted, instant, timeZone: zone };
}

function randomResult(mode, minimum, maximum, options = {}) {
  const count = options.count === undefined ? 1 : Number(options.count);
  if (mode === 'coin') {
    if (!Number.isInteger(count) || count < 1 || count > 20) throw new Error('Bilangan coin toss mesti antara 1 hingga 20.');
    return Array.from({ length: count }, () => randomInt(0, 2) === 0 ? 'Heads' : 'Tails').join(' · ');
  }
  if (mode === 'dice') {
    const sides = options.sides === undefined ? 6 : Number(options.sides);
    if (!Number.isInteger(sides) || sides < 2 || sides > 1000 || !Number.isInteger(count) || count < 1 || count > 20) throw new Error('Dadu memerlukan 2–1000 sisi dan bilangan 1–20.');
    const rolls = Array.from({ length: count }, () => randomInt(1, sides + 1));
    return count === 1 ? String(rolls[0]) : rolls.join(' + ') + ' = ' + rolls.reduce((sum, roll) => sum + roll, 0);
  }
  if (mode !== 'number') throw new Error('Jenis rawak mesti number, dice atau coin.');
  const min = minimum === undefined || minimum === null ? 1 : Number(minimum);
  const max = maximum === undefined || maximum === null ? 100 : Number(maximum);
  if (!Number.isSafeInteger(min) || !Number.isSafeInteger(max) || min > max ||
      min < -1000000 || max > 1000000) {
    throw new Error('Julat nombor mesti integer antara -1,000,000 hingga 1,000,000 dan minimum tidak melebihi maksimum.');
  }
  return String(randomInt(min, max + 1));
}

function createCurrencyRateClient({ fetchImpl = globalThis.fetch, now = Date.now } = {}) {
  if (typeof fetchImpl !== 'function') throw new TypeError('Fetch API tidak tersedia.');
  const cache = new Map();

  return {
    async getRate(baseInput, quoteInput) {
      const base = String(baseInput || '').trim().toUpperCase();
      const quote = String(quoteInput || '').trim().toUpperCase();
      if (!/^[A-Z]{3}$/.test(base) || !/^[A-Z]{3}$/.test(quote)) {
        throw new Error('Gunakan kod mata wang ISO 4217 tiga huruf, contoh USD dan MYR.');
      }
      if (base === quote) return { base, quote, rate: 1, date: 'Kadar sama mata wang' };

      const key = base + ':' + quote;
      const cached = cache.get(key);
      if (cached && cached.expiresAt > now()) {
        cache.delete(key);
        cache.set(key, cached);
        return cached.value;
      }

      const response = await fetchImpl('https://api.frankfurter.dev/v2/rate/' + base + '/' + quote, {
        headers: { accept: 'application/json' },
        signal: AbortSignal.timeout(10000)
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.message || 'Kadar mata wang tidak tersedia untuk pasangan itu.');

      const rate = Number(data.rate);
      if (!Number.isFinite(rate) || rate <= 0 || data.base !== base || data.quote !== quote || typeof data.date !== 'string') {
        throw new Error('Respons kadar mata wang tidak sah.');
      }
      const value = { base, quote, rate, date: data.date };
      cache.set(key, { value, expiresAt: now() + CACHE_TTL_MS });
      while (cache.size > MAX_CACHE_ENTRIES) cache.delete(cache.keys().next().value);
      return value;
    },
    clear() { cache.clear(); },
    get cacheSize() { return cache.size; }
  };
}

const currencyRates = createCurrencyRateClient();

function currencyLabel(amount, code) {
  try {
    return new Intl.NumberFormat('en-US', { style: 'currency', currency: code, maximumFractionDigits: 2 }).format(amount);
  } catch {
    return formatNumber(amount) + ' ' + code;
  }
}

function createEmbed(title, description, fields = []) {
  const embed = new EmbedBuilder()
    .setColor(0x5865F2)
    .setTitle(title)
    .setDescription(description)
    .setFooter({ text: 'Kirin-Bots • Utility Tools' })
    .setTimestamp();
  if (fields.length) embed.addFields(fields);
  return { embeds: [embed], allowedMentions: { parse: [] } };
}

async function runUtility(subcommand, options = {}, rateClient = currencyRates) {
  if (subcommand === 'calc') {
    const result = evaluateExpression(options.expression);
    const expression = String(options.expression).replace(/\u0060/g, "'");
    return createEmbed('Calculator', String.fromCharCode(96) + expression + String.fromCharCode(96), [
      { name: 'Result', value: '**' + formatNumber(result) + '**', inline: true }
    ]);
  }
  if (subcommand === 'currency') {
    const amount = Number(options.amount);
    if (!Number.isFinite(amount) || amount <= 0 || amount > 1e12) {
      throw new Error('Jumlah mesti lebih daripada 0 dan tidak melebihi 1 trilion.');
    }
    const rate = await rateClient.getRate(options.base, options.quote);
    const converted = amount * rate.rate;
    if (!Number.isFinite(converted)) throw new Error('Hasil tukaran di luar julat yang disokong.');
    return createEmbed('Currency Converter', currencyLabel(amount, rate.base) + ' → **' + currencyLabel(converted, rate.quote) + '**', [
      { name: 'Rate', value: '1 ' + rate.base + ' = ' + formatNumber(rate.rate) + ' ' + rate.quote, inline: true },
      { name: 'Rate date', value: rate.date, inline: true },
      { name: 'Source', value: 'Frankfurter reference rates', inline: true }
    ]);
  }
  if (subcommand === 'unit') {
    const result = convertUnit(options.category, options.amount, options.from_unit, options.to_unit);
    return createEmbed('Unit Converter', formatNumber(Number(options.amount)) + ' ' + options.from_unit + ' = **' + formatNumber(result) + ' ' + options.to_unit + '**', [
      { name: 'Category', value: String(options.category).toUpperCase(), inline: true }
    ]);
  }
  if (subcommand === 'percent') {
    const result = calculatePercentage(options.operation, options.percentage, options.amount);
    const wording = options.operation === 'of' ? 'peratus daripada' : options.operation === 'reverse' ? 'ialah peratus daripada jumlah asas' : options.operation === 'increase' ? 'selepas kenaikan' : 'selepas pengurangan';
    return createEmbed('Percentage Calculator', formatNumber(Number(options.percentage)) + '% ' + wording + ' ' + formatNumber(Number(options.amount)), [
      { name: 'Result', value: '**' + formatNumber(result) + '**', inline: true }
    ]);
  }
  if (subcommand === 'time') {
    const result = convertTime(options.timezone, options.datetime);
    return createEmbed('Time Zone Converter', result.formatted, [
      { name: 'Time zone', value: result.timeZone, inline: true },
      { name: 'Input', value: options.datetime || 'Current time', inline: true }
    ]);
  }
  if (subcommand === 'bmi') {
    const result = calculateBmi(options.weight_kg, options.height_cm);
    return createEmbed('BMI Calculator', 'BMI: **' + formatNumber(result.bmi) + '**', [
      { name: 'Adult reference category', value: result.category, inline: true },
      { name: 'Weight / Height', value: formatNumber(Number(options.weight_kg)) + ' kg / ' + formatNumber(Number(options.height_cm)) + ' cm', inline: true },
      { name: 'Adult healthy-weight reference', value: formatNumber(healthyWeightRange(options.height_cm).minimum) + '–' + formatNumber(healthyWeightRange(options.height_cm).maximum) + ' kg', inline: false }
    ]);
  }
  if (subcommand === 'random') {
    const result = randomResult(options.mode, options.minimum, options.maximum, { sides: options.sides, count: options.count });
    return createEmbed('Random Generator', '**' + result + '**', [
      { name: 'Mode', value: String(options.mode).toUpperCase(), inline: true }
    ]);
  }
  throw new Error('Utility tidak dikenali. Gunakan /utility untuk melihat fungsi tersedia.');
}

function readInteractionOptions(interaction, subcommand) {
  const options = interaction.options;
  if (subcommand === 'calc') return { expression: options.getString('expression', true) };
  if (subcommand === 'currency') return {
    amount: options.getNumber('amount', true), base: options.getString('base', true), quote: options.getString('quote', true)
  };
  if (subcommand === 'unit') return {
    category: options.getString('category', true), amount: options.getNumber('amount', true),
    from_unit: options.getString('from_unit', true), to_unit: options.getString('to_unit', true)
  };
  if (subcommand === 'percent') return {
    operation: options.getString('operation', true), percentage: options.getNumber('percentage', true),
    amount: options.getNumber('amount', true)
  };
  if (subcommand === 'time') return {
    timezone: options.getString('timezone', true), datetime: options.getString('datetime')
  };
  if (subcommand === 'bmi') return {
    weight_kg: options.getNumber('weight_kg', true), height_cm: options.getNumber('height_cm', true)
  };
  if (subcommand === 'random') return {
    mode: options.getString('mode', true), minimum: options.getInteger('minimum'), maximum: options.getInteger('maximum'), sides: options.getInteger('sides'), count: options.getInteger('count')
  };
  return {};
}

async function handleInteraction(interaction) {
  const subcommand = interaction.options.getSubcommand();
  return runUtility(subcommand, readInteractionOptions(interaction, subcommand));
}

async function handlePrefix(message, kind, rawArgs) {
  const parts = String(rawArgs || '').trim().split(/\s+/).filter(Boolean);
  try {
    let options;
    if (kind === 'calc') options = { expression: String(rawArgs || '').trim() };
    else if (kind === 'currency') options = { amount: parts[0], base: parts[1], quote: parts[2] };
    else if (kind === 'unit') options = { category: parts[0], amount: parts[1], from_unit: parts[2], to_unit: parts[3] };
    else if (kind === 'percent') options = { operation: parts[0], percentage: parts[1], amount: parts[2] };
    else if (kind === 'time') options = { timezone: parts[0], datetime: parts[1] };
    else if (kind === 'bmi') options = { weight_kg: parts[0], height_cm: parts[1] };
    else if (kind === 'random') options = { mode: parts[0], minimum: parts[1], maximum: parts[2], sides: parts[0] === 'dice' ? parts[1] : undefined, count: ['dice', 'coin'].includes(parts[0]) ? parts[2] || (parts[0] === 'coin' ? parts[1] : undefined) : undefined };
    else throw new Error('Utility prefix tidak dikenali.');
    const payload = await runUtility(kind, options);
    await message.reply(payload);
  } catch (error) {
    await message.reply({ content: '❌ ' + (error && error.message ? error.message : 'Utility gagal diproses.'), allowedMentions: { parse: [] } });
  }
}

module.exports = {
  evaluateExpression, convertUnit, calculatePercentage, calculateBmi, healthyWeightRange, convertTime,
  randomResult, createCurrencyRateClient, runUtility, handleInteraction, handlePrefix
};
