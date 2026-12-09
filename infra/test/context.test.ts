import { describe, expect, it } from "vitest";
import { contextFlag } from "../lib/context";

describe("contextFlag", () => {
  it("enables for boolean true and string 'true'", () => {
    expect(contextFlag(true)).toBe(true);
    expect(contextFlag("true")).toBe(true);
  });

  it("disables for boolean false and string 'false'", () => {
    expect(contextFlag(false, true)).toBe(false);
    expect(contextFlag("false", true)).toBe(false);
  });

  it("uses the fallback when unset", () => {
    expect(contextFlag(undefined)).toBe(false);
    expect(contextFlag(undefined, true)).toBe(true);
  });
});
