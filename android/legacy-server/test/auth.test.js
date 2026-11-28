import test from "node:test";
import assert from "node:assert/strict";
import { apiKeyAuth } from "../src/auth.js";

function mockResponse() {
  return {
    statusCode: 200,
    payload: null,
    status(code) {
      this.statusCode = code;
      return this;
    },
    json(payload) {
      this.payload = payload;
      return this;
    },
  };
}

test("rejects missing manager key", () => {
  const middleware = apiKeyAuth("a".repeat(64));
  const response = mockResponse();
  let nextCalled = false;
  middleware({ get: () => undefined }, response, () => { nextCalled = true; });
  assert.equal(response.statusCode, 401);
  assert.equal(nextCalled, false);
});

test("rejects an incorrect manager key", () => {
  const middleware = apiKeyAuth("a".repeat(64));
  const response = mockResponse();
  middleware({ get: () => "Bearer " + "b".repeat(64) }, response, () => {});
  assert.equal(response.statusCode, 401);
});

test("accepts a valid bearer key", () => {
  const key = "c".repeat(64);
  const middleware = apiKeyAuth(key);
  const response = mockResponse();
  let nextCalled = false;
  middleware({ get: () => "Bearer " + key }, response, () => { nextCalled = true; });
  assert.equal(nextCalled, true);
});
