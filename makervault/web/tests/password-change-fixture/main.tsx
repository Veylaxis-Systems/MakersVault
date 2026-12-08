// Test-only entry: the browser harness intercepts every request; no live account.
import React from "react";
import { createRoot } from "react-dom/client";
import PasswordChange from "../../src/ui/PasswordChange";
import { setSessionCsrfToken } from "../../src/lib/auth";
import "../../src/index.css";

setSessionCsrfToken("synthetic-password-fixture-csrf");

function Fixture() {
  const [changes, setChanges] = React.useState(0);
  const [cancels, setCancels] = React.useState(0);
  return <main className="p-4">
    <PasswordChange required={!new URLSearchParams(location.search).has("optional")}
      onChanged={() => setChanges(value => value + 1)} onCancel={() => setCancels(value => value + 1)} />
    <output aria-label="Successful changes">{changes}</output>
    <output aria-label="Cancellations">{cancels}</output>
  </main>;
}

createRoot(document.getElementById("root")!).render(<Fixture />);
