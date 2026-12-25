package main

import (
	"bytes"
	"context"
	"errors"
	"os/exec"
	"regexp"
	"strings"
	"time"
)

// Fixed local package identities, never supplied by a handoff URL. Native and
// explicitly configured executables take precedence over these fallbacks.
var flatpakApplications = map[string]string{
	"bambu": "com.bambulab.BambuStudio",
	"orca":  "com.orcaslicer.OrcaSlicer",
	"prusa": "com.prusa3d.PrusaSlicer",
	"kicad": "org.kicad.KiCad",
}

var flatpakRefPart = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$`)

// Do not embed bytes.Buffer: its ReaderFrom method would let io.Copy bypass Write.
type flatpakOutput struct{ buffer bytes.Buffer }

func (b *flatpakOutput) Write(value []byte) (int, error) {
	if b.buffer.Len()+len(value) > 4096 {
		return 0, errors.New("Flatpak discovery output exceeds limit")
	}
	return b.buffer.Write(value)
}

func installedFlatpakRef(command, scope, app string) (string, error) {
	ctx, cancel := context.WithTimeout(context.Background(), time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, command, "info", scope, "--show-ref", app)
	cmd.WaitDelay = 100 * time.Millisecond
	var output flatpakOutput
	cmd.Stdout = &output
	if err := cmd.Run(); err != nil {
		return "", err
	}
	return strings.TrimSpace(output.buffer.String()), nil
}

func flatpakArguments(app string, probe func(scope, app string) (string, error)) []string {
	for _, scope := range []string{"--user", "--system"} {
		ref, err := probe(scope, app)
		parts := strings.Split(ref, "/")
		if err != nil || len(parts) != 4 || parts[0] != "app" || parts[1] != app ||
			!flatpakRefPart.MatchString(parts[2]) || !flatpakRefPart.MatchString(parts[3]) {
			continue
		}
		// KiCad needs the sibling drawings. Its normal home access covers the
		// bridge cache. Forwarding only the descriptor would hide those files.
		if app == "org.kicad.KiCad" {
			return []string{"run", scope, "--arch=" + parts[2], "--branch=" + parts[3], app, "{file}"}
		}
		// The document portal forwards only the downloaded file into the sandbox.
		// Do not grant host filesystem access or mutate Flatpak overrides.
		return []string{"run", scope, "--arch=" + parts[2], "--branch=" + parts[3], "--file-forwarding", app, "@@", "{file}", "@@"}
	}
	return nil
}

func resolveFlatpakAdapter(id string) (string, []string) {
	app, known := flatpakApplications[id]
	if !known {
		return "", nil
	}
	command, err := exec.LookPath("flatpak")
	if err != nil {
		return "", nil
	}
	command, err = canonicalLocalExecutable(command, false)
	if err != nil {
		return "", nil
	}
	args := flatpakArguments(app, func(scope, app string) (string, error) {
		return installedFlatpakRef(command, scope, app)
	})
	if args == nil {
		return "", nil
	}
	return command, args
}
