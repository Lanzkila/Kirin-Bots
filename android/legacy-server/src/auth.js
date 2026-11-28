import { timingSafeEqual } from "node:crypto";

export function apiKeyAuth(expectedKey) {
  return (req, res, next) => {
    const authorization = req.get("authorization") || "";
    const suppliedKey = authorization.replace(/^Bearer\s+/i, "");
    const expected = Buffer.from(expectedKey || "");
    const supplied = Buffer.from(suppliedKey);

    const valid =
      expected.length > 0 &&
      supplied.length === expected.length &&
      timingSafeEqual(supplied, expected);

    if (!valid) {
      return res.status(401).json({ error: "Unauthorized" });
    }
    return next();
  };
}
