import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import PasswordChange from "./PasswordChange";

describe("password change form", () => {
  it("starts masked with individually labelled, non-submitting visibility controls", () => {
    const html = renderToStaticMarkup(<PasswordChange required onChanged={() => {}} onCancel={() => {}} />);
    expect(html.match(/type="password"/g)).toHaveLength(3);
    for (const label of ["current password", "new password", "confirm new password"]) {
      expect(html).toContain(`type="button" aria-label="Show ${label}"`);
    }
    expect(html.match(/aria-controls=/g)).toHaveLength(3);
    expect(html.match(/<label for=/g)).toHaveLength(3);
    expect(html).toContain('autoComplete="current-password"');
    expect(html.match(/autoComplete="new-password"/g)).toHaveLength(2);
    expect(html.match(/maxLength="4096"/g)).toHaveLength(3);
    expect(html.match(/minLength="15"/g)).toHaveLength(2);
    expect(html).toContain("Choose a new password");
    expect(html).toContain("Sign out");
    expect(html).toContain('disabled="" type="submit"');
  });

  it("reserves a polite confirmation status without reporting an empty match", () => {
    const html = renderToStaticMarkup(<PasswordChange onChanged={() => {}} onCancel={() => {}} />);
    expect(html).toContain('role="status" aria-live="polite" aria-atomic="true"');
    expect(html).toContain('aria-describedby=');
    expect(html).not.toContain('aria-invalid="true"');
    expect(html).not.toContain("Passwords match.");
    expect(html).not.toContain("Passwords do not match yet.");
    expect(html).toContain("Cancel");
    expect(html).not.toContain("Sign out");
  });
});
