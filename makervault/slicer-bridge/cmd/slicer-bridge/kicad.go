package main

import (
	"archive/zip"
	"bytes"
	"encoding/binary"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"os"
	"path/filepath"
	"strings"
	"unicode/utf8"
)

const (
	maxProjectBytes    = 512 << 20
	maxProjectEntries  = 4096
	maxDescriptorBytes = 2 << 20
)

func openKiCadProject(request ProtocolRequest, cfg Config, dir string, adapter ResolvedAdapter) error {
	// Only a successful launch leaves a local copy. Each open gets a new private
	// directory so it can never overwrite an earlier session's edits.
	work, err := os.MkdirTemp(dir, "KiCad-")
	if err != nil {
		return err
	}
	keep := false
	defer func() {
		if !keep {
			os.RemoveAll(work)
		}
	}()
	archive, err := downloadGrantedFile(request, cfg, work)
	if err != nil {
		return err
	}
	dest := filepath.Join(work, "project")
	if err := os.Mkdir(dest, 0700); err != nil {
		return err
	}
	project, err := unpackKiCad(archive, dest)
	if err != nil {
		return fmt.Errorf("cannot open KiCad project: %w", err)
	}
	if err := os.Remove(archive); err != nil {
		return err
	}
	if err := launchCommand(adapter.Command, adapter.Args, project); err != nil {
		return err
	}
	keep = true
	return nil
}

// Extra files remain in the original archive. Only materialize design inputs
// and common documentation, never scripts, jobs, shortcuts or executable bits.
func kiCadInput(name string) bool {
	switch strings.ToLower(filepath.Base(name)) {
	case "fp-lib-table", "sym-lib-table", "design-block-lib-table":
		return true
	}
	switch strings.ToLower(filepath.Ext(name)) {
	case ".kicad_pro", ".kicad_sch", ".kicad_pcb", ".kicad_mod", ".kicad_sym",
		".kicad_dru", ".kicad_wks", ".kicad_dbl", ".kicad_blocks",
		".step", ".stp", ".wrl", ".stl", ".idf", ".dxf", ".svg", ".png", ".jpg",
		".pdf", ".txt", ".md", ".csv", ".gbr", ".gbrjob", ".drl", ".pos":
		return true
	}
	return false
}

// Bound the directory before archive/zip allocates an object for each entry.
// Match the API's ordinary, single-disk ZIP format with no ZIP64 locator.
func projectReader(src *os.File) (*zip.Reader, error) {
	info, err := src.Stat()
	if err != nil {
		return nil, err
	}
	const endSize, maxComment, locatorSize = 22, 65535, 20
	tail := make([]byte, min(info.Size(), endSize+maxComment+locatorSize))
	if _, err := src.ReadAt(tail, info.Size()-int64(len(tail))); err != nil {
		return nil, err
	}
	pos := bytes.LastIndex(tail, []byte("PK\x05\x06"))
	if pos < 0 || len(tail)-pos < endSize {
		return nil, zip.ErrFormat
	}
	end := tail[pos:]
	le := binary.LittleEndian
	entries := le.Uint16(end[10:])
	size, offset := int64(le.Uint32(end[12:])), int64(le.Uint32(end[16:]))
	if le.Uint32(end[4:]) != 0 || le.Uint16(end[8:]) != entries || entries == 0 || entries > maxProjectEntries ||
		size > 2<<20 || len(end) != endSize+int(le.Uint16(end[20:])) || offset+size+int64(len(end)) != info.Size() ||
		(pos >= locatorSize && string(tail[pos-locatorSize:pos-locatorSize+4]) == "PK\x06\x07") {
		return nil, errors.New("unsupported or oversized project directory")
	}
	return zip.NewReader(src, info.Size())
}

func unpackKiCad(archive, dest string) (string, error) {
	src, err := os.Open(archive)
	if err != nil {
		return "", err
	}
	defer src.Close()
	reader, err := projectReader(src)
	if err != nil {
		return "", err
	}
	if len(reader.File) > maxProjectEntries {
		return "", errors.New("too many project files")
	}
	var project string
	var total uint64
	seen := map[string]bool{}
	files := map[string]bool{}
	for _, f := range reader.File {
		name := strings.TrimSuffix(f.Name, "/")
		key := strings.ToLower(name)
		if !fs.ValidPath(name) || name == "." || !utf8.ValidString(name) || len(name) > 1024 ||
			strings.ContainsAny(name, "\\:<>\"|?*\x00") || !filepath.IsLocal(name) || seen[key] ||
			(!f.Mode().IsRegular() && !f.Mode().IsDir()) || f.Flags&1 != 0 ||
			(f.Method != zip.Store && f.Method != zip.Deflate) {
			return "", errors.New("unsafe, duplicate or unsupported archive entry")
		}
		for _, part := range strings.Split(name, "/") {
			if strings.HasSuffix(part, ".") || strings.HasSuffix(part, " ") || strings.IndexFunc(part, func(r rune) bool { return r < 32 }) >= 0 {
				return "", errors.New("invalid project filename")
			}
		}
		seen[key] = true
		if f.UncompressedSize64 > maxProjectBytes-total || (f.UncompressedSize64 > 0 &&
			f.CompressedSize64 < (f.UncompressedSize64+199)/200) {
			return "", errors.New("project exceeds expansion limits")
		}
		total += f.UncompressedSize64
		if f.Mode().IsDir() {
			continue
		}
		files[name] = true
		if strings.HasSuffix(key, ".kicad_pro") {
			if project != "" || f.UncompressedSize64 > maxDescriptorBytes {
				return "", errors.New("ambiguous or oversized project descriptor")
			}
			project = name
		}
	}
	stem := strings.TrimSuffix(project, filepath.Ext(project))
	if project == "" || (!files[stem+".kicad_pcb"] && !files[stem+".kicad_sch"]) {
		return "", errors.New("missing KiCad project or matching drawing")
	}
	root, err := os.OpenRoot(dest)
	if err != nil {
		return "", err
	}
	defer root.Close()
	for _, f := range reader.File {
		if !f.Mode().IsRegular() || !kiCadInput(f.Name) {
			continue
		}
		if err := copyKiCadInput(root, f); err != nil {
			return "", err
		}
	}
	path := filepath.FromSlash(project)
	data, err := root.ReadFile(path)
	var descriptor map[string]json.RawMessage
	if err != nil || json.Unmarshal(bytes.TrimPrefix(data, []byte("\xef\xbb\xbf")), &descriptor) != nil || descriptor == nil {
		return "", errors.New("invalid KiCad project descriptor")
	}
	return filepath.Abs(filepath.Join(dest, path))
}

func copyKiCadInput(root *os.Root, f *zip.File) error {
	name := filepath.FromSlash(f.Name)
	if err := root.MkdirAll(filepath.Dir(name), 0700); err != nil {
		return err
	}
	src, err := f.Open()
	if err != nil {
		return err
	}
	defer src.Close()
	dst, err := root.OpenFile(name, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
	if err != nil {
		return err
	}
	n, copyErr := io.Copy(dst, io.LimitReader(src, int64(f.UncompressedSize64)+1))
	closeErr := dst.Close()
	if copyErr != nil || uint64(n) != f.UncompressedSize64 {
		return errors.New("invalid KiCad file length or checksum")
	}
	return closeErr
}
