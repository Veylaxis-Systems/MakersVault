import React from "react";
import { Eye, EyeOff } from "lucide-react";

import { changeOwnPassword, type LoginResult } from "../lib/api";
import { confirmCurrentAuthentication } from "../lib/passkeyFlows";


type Props = {
  required?: boolean;
  onChanged: (session: LoginResult) => void;
  onCancel?: () => void;
};

function PasswordField({ label, visible, onToggle, ...inputProps }: React.InputHTMLAttributes<HTMLInputElement> & {
  label: string;
  visible: boolean;
  onToggle: () => void;
}) {
  const id = React.useId();
  const toggleLabel = `${visible ? "Hide" : "Show"} ${label.toLowerCase()}`;

  return (
    <div className="flex flex-col gap-1 text-sm">
      <label htmlFor={id}>{label}</label>
      <div className="flex gap-2">
        <input
          {...inputProps}
          id={id}
          className="min-w-0 flex-1 rounded-md border border-panel-strong bg-panel px-3 py-2"
          type={visible ? "text" : "password"}
          autoCapitalize="none"
          spellCheck={false}
          maxLength={4096}
          required
        />
        <button
          className="flex min-h-11 min-w-11 shrink-0 items-center justify-center rounded-md border border-panel-strong bg-panel text-muted hover:text-[var(--mv-text)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--mv-accent)]"
          type="button"
          aria-label={toggleLabel}
          aria-controls={id}
          title={toggleLabel}
          onClick={onToggle}
        >
          {visible ? <EyeOff size={18} aria-hidden="true" /> : <Eye size={18} aria-hidden="true" />}
        </button>
      </div>
    </div>
  );
}


export default function PasswordChange({ required = false, onChanged, onCancel }: Props) {
  const [password, setPassword] = React.useState("");
  const [confirmation, setConfirmation] = React.useState("");
  const [currentPassword, setCurrentPassword] = React.useState("");
  const [saving, setSaving] = React.useState(false);
  const [message, setMessage] = React.useState<string | null>(null);
  const [showCurrentPassword, setShowCurrentPassword] = React.useState(false);
  const [showPassword, setShowPassword] = React.useState(false);
  const [showConfirmation, setShowConfirmation] = React.useState(false);
  const confirmationStatusId = React.useId();
  const hasConfirmation = confirmation.length > 0;
  const passwordsMatch = password === confirmation;

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (saving) return;
    if (!passwordsMatch) return;
    setSaving(true);
    setMessage(null);
    try {
      await confirmCurrentAuthentication(currentPassword);
      const session = await changeOwnPassword(password);
      setCurrentPassword("");
      setPassword("");
      setConfirmation("");
      setShowCurrentPassword(false);
      setShowPassword(false);
      setShowConfirmation(false);
      onChanged(session);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Password change failed");
    } finally {
      setSaving(false);
    }
  };

  return (
    <form className="mx-auto flex w-full max-w-lg flex-col gap-4 rounded-xl border border-panel bg-panel-soft p-6 shadow-xl" onSubmit={submit}>
      <div>
        <h2 className="text-xl font-semibold">{required ? "Choose a new password" : "Change password"}</h2>
        <p className="mt-1 text-sm text-muted">
          Use at least 15 characters. Spaces and Unicode are supported; composition rules are not required.
        </p>
        {required && <p className="mt-2 text-sm">Your temporary or legacy password must be replaced before opening the vault.</p>}
      </div>
      <PasswordField label="Current password" autoComplete="current-password" value={currentPassword}
        onChange={event => setCurrentPassword(event.target.value)} visible={showCurrentPassword}
        onToggle={() => setShowCurrentPassword(value => !value)} />
      <PasswordField label="New password" autoComplete="new-password" minLength={15} value={password}
        onChange={event => setPassword(event.target.value)} visible={showPassword}
        onToggle={() => setShowPassword(value => !value)} />
      <div className="flex flex-col gap-1">
        <PasswordField label="Confirm new password" autoComplete="new-password" minLength={15} value={confirmation}
          onChange={event => setConfirmation(event.target.value)} visible={showConfirmation}
          onToggle={() => setShowConfirmation(value => !value)} aria-describedby={confirmationStatusId}
          aria-invalid={hasConfirmation && !passwordsMatch ? true : undefined} />
        <p id={confirmationStatusId} role="status" aria-live="polite" aria-atomic="true"
          className={`text-sm ${passwordsMatch ? "text-emerald-700 dark:text-emerald-300" : "text-red-700 dark:text-red-300"}`}>
          {hasConfirmation ? (passwordsMatch ? "Passwords match." : "Passwords do not match yet.") : ""}
        </p>
      </div>
      {message && <p className="text-sm text-red-700 dark:text-red-300" aria-live="polite">{message}</p>}
      <div className="flex gap-2">
        <button className="rounded-md bg-accent px-3 py-2 text-sm disabled:opacity-50" disabled={saving || !currentPassword || password.length < 15 || confirmation.length < 15 || !passwordsMatch} type="submit">{saving ? "Changing…" : "Change password"}</button>
        {onCancel && <button className="rounded-md border border-panel-strong px-3 py-2 text-sm" type="button" onClick={onCancel}>{required ? "Sign out" : "Cancel"}</button>}
      </div>
    </form>
  );
}
