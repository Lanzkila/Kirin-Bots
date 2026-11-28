const MAX_ENTRIES = 250;
const entries = [];

export const logger = {
  add(level, message) {
    const entry = {
      timestamp: new Date().toISOString(),
      level: String(level).toLowerCase(),
      message: String(message).replace(/[\r\n]+/g, " ").slice(0, 500),
    };
    entries.push(entry);
    if (entries.length > MAX_ENTRIES) entries.shift();
    const output = "[" + entry.level.toUpperCase() + "] " + entry.message;
    if (entry.level === "error") console.error(output);
    else console.log(output);
    return entry;
  },
  list() {
    return entries.slice();
  },
};
