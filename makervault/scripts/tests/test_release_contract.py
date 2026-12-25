import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


SCRIPTS = Path(__file__).resolve().parents[1]


def load_script(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


contract = load_script("verify-release-contract")
metadata = load_script("release-metadata")
versioning = load_script("validate-release-version")


class ReleaseRepositoryTests(unittest.TestCase):
    def test_release_defaults_must_agree_with_tag(self):
        defaults = [f'version="{contract.TAG}"', f"release=${{MAKERSVAULT_RELEASE:-{contract.TAG}}}",
                    f"--notes-file {contract.RELEASE_NOTES}"]
        contract.verify_release_defaults(*defaults)
        for index in range(len(defaults)):
            stale = defaults.copy()
            stale[index] = stale[index].replace(contract.TAG, "v0.0.0")
            with self.subTest(index=index), self.assertRaises(RuntimeError):
                contract.verify_release_defaults(*stale)

    def test_stable_and_numbered_beta_match_package_base(self):
        for version in ('v5.2.0', 'v5.2.0-beta.1', 'v5.2.0-beta.12'):
            with self.subTest(version=version):
                versioning.validate(version, '5.2.0')

    def test_version_refuses_unmatched_base_and_loose_tags(self):
        for version in ('latest','beta','5.2.0','v5.2.1','v5.2.1-beta.1','v5.2.0-beta',
                        'v5.2.0-beta.0','v5.2.0-beta.01','v05.2.0','v5.2.0-rc.1','v5.2.0\n',
                        'v5.2.0-beta.1;echo bad','v5.2.0-beta.1+untracked'):
            with self.subTest(version=version), self.assertRaises(ValueError):
                versioning.validate(version, '5.2.0')

    def test_local_builder_validates_before_build_and_never_pushes(self):
        source = (SCRIPTS / 'build-release.sh').read_text()
        self.assertLess(source.index('validate-release-version.py'), source.index('docker build '))
        self.assertNotIn('docker push', source)
        self.assertNotIn('--push', source)

    def setUp(self):
        self.guard = "    if: github.repository == 'Veylaxis-Systems/MakersVault'\n"
        self.workflow = "jobs:\n  verify:\n    runs-on: ubuntu-latest\n  publish:\n" + self.guard + "    needs: verify\n"

    def test_canonical_repository_is_allowed(self):
        contract.verify_publication_repository(self.workflow)

    def test_old_owner_fork_and_lookalike_are_rejected(self):
        for repository in ("VincentCinque/MakersVault", "contributor/MakersVault", "GhostLabs-ent/MakersVault-copy"):
            with self.subTest(repository=repository), self.assertRaises(RuntimeError):
                contract.verify_publication_repository(self.workflow.replace(contract.REPOSITORY, repository))

    def test_missing_or_broadened_guard_is_rejected(self):
        for guard in ("", "    if: true\n", self.guard.rstrip() + " || true\n", self.guard + "    if: true\n"):
            with self.subTest(guard=guard), self.assertRaises(RuntimeError):
                contract.verify_publication_repository(self.workflow.replace(self.guard, guard))

    def test_comment_or_other_job_does_not_supply_the_guard(self):
        for workflow in (
            "# " + self.guard.strip() + "\n" + self.workflow.replace(self.guard, ""),
            self.workflow.replace("    runs-on: ubuntu-latest\n", self.guard).replace("  publish:\n" + self.guard, "  publish:\n"),
            self.workflow.replace(self.guard, "      " + self.guard.strip() + "\n"),
        ):
            with self.subTest(workflow=workflow), self.assertRaises(RuntimeError):
                contract.verify_publication_repository(workflow)

    def test_missing_or_duplicate_publish_job_is_rejected(self):
        for workflow in ("jobs:\n  verify:\n" + self.guard, self.workflow + "  publish:\n" + self.guard):
            with self.subTest(workflow=workflow), self.assertRaises(RuntimeError):
                contract.verify_publication_repository(workflow)

    def test_oci_source_requires_exact_canonical_url(self):
        label = f'LABEL org.opencontainers.image.source="{contract.SOURCE_URL}"\n'
        contract.verify_source_label(label)
        for value in ("", label + label, label.replace(contract.REPOSITORY, "VincentCinque/MakersVault"),
                      label.replace(contract.REPOSITORY, contract.REPOSITORY + "-copy")):
            with self.subTest(value=value), self.assertRaises(RuntimeError):
                contract.verify_source_label(value)

    def test_go_verification_release_and_scan_must_match(self):
        image = "golang:1.26.12@sha256:" + "a" * 64
        sources = {"test": image, "release": image, "audit": image}
        contract.verify_go_toolchain(sources)
        for mismatch in ("golang:1.26.12", image.replace("1.26.12", "1.26.11"),
                         image.replace("a" * 64, "b" * 64)):
            with self.subTest(mismatch=mismatch), self.assertRaises(RuntimeError):
                contract.verify_go_toolchain({**sources, "release": mismatch})

    def test_api_verification_preserves_permission_denials(self):
        # Permission/refusal tests must not run with root's DAC override; this is
        # the command used by local verification and the release workflow.
        source = (SCRIPTS.parents[1] / "Makefile").read_text()
        recipe = source.split("verify-api:\n", 1)[1].split("\nverify-web:", 1)[0]
        runs = [line for line in recipe.splitlines() if line.startswith("\tdocker run ")]
        self.assertEqual(len(runs), 1)
        for required in ("--user 1000:1000", "--cap-drop ALL", "--security-opt no-new-privileges", "--network none"):
            self.assertIn(required, runs[0])

    def test_smoke_requires_exact_current_schema(self):
        source = (SCRIPTS / "container-smoke.sh").read_text()
        self.assertIn('  "MakersVault schema version: 19") ;;', source)
        self.assertNotIn('schema version: 18', source)
        self.assertNotIn('*"schema version:', source)

    def test_metadata_accepts_canonical_image_and_refuses_old_owner(self):
        labels = {"org.opencontainers.image.version": "v5.2.0",
                  "org.opencontainers.image.revision": "fixture-revision",
                  "org.opencontainers.image.created": "fixture-date",
                  "org.opencontainers.image.source": contract.SOURCE_URL}
        image = {"Id": "sha256:fixture", "Config": {"Labels": labels}}
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "image.json"
            target.write_text(json.dumps([image]), encoding="utf-8")
            with patch.object(metadata, "normalized_runtime_digests", return_value=("config", "filesystem")) as inspect:
                result = metadata.image_record(target, "v5.2.0", "fixture-revision", "fixture-date")
                self.assertEqual(result["labels"]["org.opencontainers.image.source"], contract.SOURCE_URL)
                inspect.assert_called_once()
            labels["org.opencontainers.image.source"] = "https://github.com/VincentCinque/MakersVault"
            target.write_text(json.dumps([image]), encoding="utf-8")
            with patch.object(metadata, "normalized_runtime_digests") as inspect, self.assertRaises(RuntimeError):
                metadata.image_record(target, "v5.2.0", "fixture-revision", "fixture-date")
            inspect.assert_not_called()


if __name__ == "__main__":
    unittest.main()
