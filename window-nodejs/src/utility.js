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
  if (typeof source !== 'string' || !source.trim() || source.length > MAX_EXPRESSION_LENGTH) {
    throw new Error('Masukkan formula matematik yang sah (maksimum 160 aksara).');
  }
  const input = source.trim();
  const pattern = /\s*(?:(\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?|([a-zA-Z]+)|(\*\*|[+\-*/%^(),]))/y;
  const tokens = [];
  let offset = 0;
  while (offset < input.length) {
    pattern.lastIndex = offset;
    const match = pattern.exec(input);
    if (!match) throw new Error('Formula mengandungi aksara atau operator yang tidak disokong.');
    const value = match[0].trim();
    if (value) {
      tokens.push({ value, type: match[1] ? 'number' : match[2] ? 'name' : 'operator' });
    }
    offset = pattern.lastIndex;
    if (tokens.length > MAX_TOKENS) throw new Error('Formula terlalu panjang.');
  }
  return tokens;
}

function evaluateExpression(source) {
  const tokens = tokenizeExpression(source);
  let index = 0;
  const peek = () => tokens[index] || null;
  const take = () => tokens[index++] || null;
  const expect = value => {
    const token = take();
    if (!token || token.value !== value) throw new Error('Kurungan atau argumen formula tidak lengkap.');
  };

  function parseExpression(minPrecedence) {
    const token = take();
    if (!token) throw new Error('Formula tidak lengkap.');
    let left;

    if (token.type === 'number') {
      left = Number(token.value);
    } else if (token.value === '+' || token.value === '-') {
      const value = parseExpression(3);
      left = token.value === '-' ? -value : value;
    } else if (token.value === '(') {
      left = parseExpression(0);
      expect(')');
    } else if (token.type === 'name') {
      const name = token.value.toLowerCase();
      if (name !== 'sqrt' && name !== 'abs') {
        throw new Error('Fungsi yang dibenarkan hanya sqrt() dan abs().');
      }
      expect('(');
      const value = parseExpression(0);
      expect(')');
      if (name === 'sqrt') {
        if (value < 0) throw new Error('Akar kuasa dua tidak menerima nombor negatif.');
        left = Math.sqrt(value);
      } else {
        left = Math.abs(value);
      }
    } else {
      throw new Error('Formula tidak bermula dengan nombor atau kurungan yang sah.');
    }

    while (peek() && peek().type === 'operator') {
      const operator = peek().value;
      const precedence = ({ '+': 1, '-': 1, '*': 2, '/': 2, '%': 2, '^': 4, '**': 4 })[operator];
      if (precedence === undefined || precedence < minPrecedence) break;
      take();
      const right = parseExpression(precedence + (operator === '^' || operator === '**' ? 0 : 1));
      if ((operator === '/' || operator === '%') && right === 0) {
        throw new Error('Tidak boleh bahagi dengan sifar.');
      }
      if ((operator === '^' || operator === '**') && Math.abs(right) > 100) {
        throw new Error('Kuasa terlalu besar.');
      }
      if (operator === '+') left += right;
      else if (operator === '-') left -= right;
      else if (operator === '*') left *= right;
      else if (operator === '/') left /= right;
      else if (operator === '%') left %= right;
      else left = left ** right;
      if (!Number.isFinite(left) || Math.abs(left) > 1e100) {
        throw new Error('Hasil pengiraan terlalu besar atau tidak sah.');
      }
    }
    return left;
  }

  const result = parseExpression(0);
  if (index !== tokens.length) throw new Error('Formula mengandungi operator atau argumen berlebihan.');
  return result;
}

const UNIT_TABLES = Object.freeze({
  length: Object.freeze({ mm: 0.001, cm: 0.01, m: 1, km: 1000, in: 0.0254, ft: 0.3048, yd: 0.9144, mi: 1609.344 }),
  mass: Object.freeze({ mg: 0.001, g: 1, kg: 1000, t: 1000000, oz: 28.349523125, lb: 453.59237 }),
  speed: Object.freeze({ 'm/s': 1, 'km/h': 1 / 3.6, mph: 0.44704, knot: 0.5144444444444445 })
});

function convertUnit(category, amount, fromUnit, toUnit) {
  const value = Number(amount);
  if (!Number.isFinite(value)) throw new Error('Jumlah unit mesti nombor yang sah.');
  const from = String(fromUnit || '').trim().toLowerCase();
  const to = String(toUnit || '').trim().toLowerCase();

  if (category === 'temperature') {
    if (!['c', 'f', 'k'].includes(from) || !['c', 'f', 'k'].includes(to)) {
      throw new Error('Suhu menggunakan unit C, F atau K.');
    }
    const celsius = from === 'c' ? value : from === 'f' ? (value - 32) * 5 / 9 : value - 273.15;
    const result = to === 'c' ? celsius : to === 'f' ? celsius * 9 / 5 + 32 : celsius + 273.15;
    if ((from === 'k' && value < 0) || (to === 'k' && result < 0)) {
      throw new Error('Suhu tidak boleh berada di bawah sifar mutlak.');
    }
    return result;
  }

  const table = UNIT_TABLES[category];
  if (!table || !Object.hasOwn(table, from) || !Object.hasOwn(table, to)) {
    throw new Error('Unit tidak sepadan dengan kategori yang dipilih.');
  }
  return value * table[from] / table[to];
}

function calculatePercentage(operation, percentage, amount) {
  const rate = Number(percentage);
  const value = Number(amount);
  if (!Number.isFinite(rate) || rate < 0 || rate > 1000000 || !Number.isFinite(value)) {
    throw new Error('Nilai peratus atau jumlah tidak sah.');
  }
  let result;
  if (operation === 'of') result = value * rate / 100;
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

function randomResult(mode, minimum, maximum) {
  if (mode === 'coin') return randomInt(0, 2) === 0 ? 'Heads' : 'Tails';
  if (mode === 'dice') return String(randomInt(1, 7));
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
    const wording = options.operation === 'of' ? 'peratus daripada' : options.operation === 'increase' ? 'selepas kenaikan' : 'selepas pengurangan';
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
      { name: 'Weight / Height', value: formatNumber(Number(options.weight_kg)) + ' kg / ' + formatNumber(Number(options.height_cm)) + ' cm', inline: true }
    ]);
  }
  if (subcommand === 'random') {
    const result = randomResult(options.mode, options.minimum, options.maximum);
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
    mode: options.getString('mode', true), minimum: options.getInteger('minimum'), maximum: options.getInteger('maximum')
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
    else if (kind === 'random') options = { mode: parts[0], minimum: parts[1], maximum: parts[2] };
    else throw new Error('Utility prefix tidak dikenali.');
    const payload = await runUtility(kind, options);
    await message.reply(payload);
  } catch (error) {
    await message.reply({ content: '❌ ' + (error && error.message ? error.message : 'Utility gagal diproses.'), allowedMentions: { parse: [] } });
  }
}

module.exports = {
  evaluateExpression, convertUnit, calculatePercentage, calculateBmi, convertTime,
  randomResult, createCurrencyRateClient, runUtility, handleInteraction, handlePrefix
};
