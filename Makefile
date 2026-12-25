.PHONY: verify verify-api verify-web verify-bridge verify-compose verify-smoke verify-containment verify-passkeys verify-release verify-harness verify-lifecycle verify-feedback

verify: verify-api verify-web verify-bridge verify-compose verify-smoke verify-containment verify-passkeys verify-release verify-harness verify-lifecycle verify-feedback

verify-feedback:
	sh makervault/scripts/feedback-browser-smoke.sh

verify-api:
	docker build --target test -t makersvault-api-gate0-test makervault/api
	docker run --rm --network none --user 1000:1000 --cap-drop ALL --security-opt no-new-privileges makersvault-api-gate0-test

verify-web:
	docker build --target test -t makersvault-web-gate0-test makervault/web

verify-bridge:
	docker run --rm \
		-v "$(CURDIR)/makervault/slicer-bridge:/src" \
		-w /src golang:1.26.12@sha256:32e4116251cf38ec753a68834050bf4c973d3fd6678ffc02a0d932d1bcd4b0f3 \
		sh -c 'go test ./... && go build -o /tmp/makersvault-bridge ./cmd/slicer-bridge'

verify-compose:
	cd makervault && docker compose -f docker-compose.yml config -q
	cd makervault && AUTH_PASSWORD=compose-verification-password AUTH_SECRET=compose-verification-signing-secret-32-bytes docker compose --env-file /dev/null -f docker-compose.deploy.yml config -q
	cd makervault && AUTH_PASSWORD=compose-verification-password AUTH_SECRET=compose-verification-signing-secret-32-bytes docker compose --env-file /dev/null -f docker-deploy.yml config -q
	cd makervault && ./scripts/verify-compose-security.sh
	python3 makervault/scripts/verify-compose-privileges.py
	cd makervault && docker compose -f docker-compose.yml -f docker-compose.smoke.yml config -q
	cd makervault && docker compose -f docker-compose.yml -f docker-compose.preview-benchmark.yml config -q
	cd makervault && docker compose -f docker-compose.yml -f docker-compose.organization-benchmark.yml config -q
	cd makervault && docker compose -f docker-compose.yml -f docker-compose.mount-scan-verification.yml config -q

verify-smoke:
	./makervault/scripts/container-smoke.sh

verify-containment:
	docker build --target runtime -t makersvault-api-containment-test makervault/api
	python3 makervault/scripts/verify-container-privileges.py --api-image makersvault-api-containment-test

verify-release:
	python3 makervault/scripts/verify-release-contract.py

verify-passkeys:
	./makervault/scripts/passkey-browser-smoke.sh

verify-harness:
	python3 -m unittest discover -s makervault/scripts/tests -v
	docker run --rm -v "$(CURDIR)/makervault/benchmarks:/bench:ro" \
		node:22-alpine@sha256:fe4f6d74e20370acb04ad889077d14d0f64a9c8ea6a42bc60cddf1e844699914 \
		sh -c 'node --check /bench/preview/preview-baseline.mjs && node --check /bench/organization/organization-baseline.mjs && node --check /bench/organization/mount-scan-verification.mjs && node --check /bench/organization/tls-probe.mjs && node --check /bench/organization/request-order-regression.mjs && node --check /bench/organization/folder-picker-regression.mjs && node --check /bench/organization/sidebar-menu-regression.mjs && node --test /bench/session-client.test.mjs /bench/first-visible-card.test.mjs /bench/organization/chromium-profile.test.mjs /bench/organization/organization-timing.test.mjs /bench/preview/detail-profile.test.mjs'

verify-lifecycle:
	python3 makervault/scripts/gate13-lifecycle-drill.py --allow-dirty
