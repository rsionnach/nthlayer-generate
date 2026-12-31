# Changelog

## [7.2.12](https://github.com/rsionnach/nthlayer-generate/compare/v7.2.11...v7.2.12) (2026-12-31)


### Bug Fixes

* alerts show lists a rule of severity info (opensrm-bcct) ([f5051e8](https://github.com/rsionnach/nthlayer-generate/commit/f5051e876821377b2ed18ae619c106a1df804c98))
* dashboard panels are coloured by their own limits (opensrm-ehc9y) ([5ebc5c9](https://github.com/rsionnach/nthlayer-generate/commit/5ebc5c901b184204642f5ef3c3cfb01424a4308c))
* Kubernetes restart and OOM panels show counts (opensrm-ehc9y) ([8d33cdb](https://github.com/rsionnach/nthlayer-generate/commit/8d33cdb566d279183636a3dd54dbd95a4df4fcf1))
* read Elasticsearch health from its colour (opensrm-ehc9y) ([18552bc](https://github.com/rsionnach/nthlayer-generate/commit/18552bc78e48f1da07ac93130d325f67669137b2))
* the CLI prints names in brackets as they are (opensrm-bcct) ([33f889a](https://github.com/rsionnach/nthlayer-generate/commit/33f889a503b4a6a7b26cf38712a19765744ef758))

## [7.2.11](https://github.com/rsionnach/nthlayer-generate/compare/v7.2.10...v7.2.11) (2026-12-31)


### Bug Fixes

* secret store and policies file say what is wrong (opensrm-qz42t) ([f96e85b](https://github.com/rsionnach/nthlayer-generate/commit/f96e85b0b77c78220ab490b7b0faf59af6fed3a1))


### Documentation

* fold in the advisory notes (opensrm-yiqo1) ([1553e9d](https://github.com/rsionnach/nthlayer-generate/commit/1553e9dc0d1161fa78710c3ab0def40f86b7dc95))

## [7.2.10](https://github.com/rsionnach/nthlayer-generate/compare/v7.2.9...v7.2.10) (2026-12-30)


### Bug Fixes

* validate says what to do about a refused key (opensrm-6ic1l) ([6c1c184](https://github.com/rsionnach/nthlayer-generate/commit/6c1c184e5b722db68ae2ae58c9c0647536c758a2))


### Code Refactoring

* drop the rewrite of false properties (opensrm-6ic1l) ([57187de](https://github.com/rsionnach/nthlayer-generate/commit/57187dee8cee813a1a0c5dac1e356cf50433713e))


### Documentation

* say why a refused key has a description · opensrm-6ic1l ([4bfcfe0](https://github.com/rsionnach/nthlayer-generate/commit/4bfcfe0c8a12c361bbc0e582ae9366c85bdb827c))

## [7.2.9](https://github.com/rsionnach/nthlayer-generate/compare/v7.2.8...v7.2.9) (2026-12-30)


### Bug Fixes

* report misshapen policies files (opensrm-gf7sq) ([2d23238](https://github.com/rsionnach/nthlayer-generate/commit/2d23238b5adf76f0a7aa2bd765eacc9211d524cd))
* write credentials.yaml whole or not at all (opensrm-gf7sq) ([a5f4785](https://github.com/rsionnach/nthlayer-generate/commit/a5f47856326750e09c067edcab609d67cb032191))


### Documentation

* say what the credentials write keeps · opensrm-gf7sq ([22c5967](https://github.com/rsionnach/nthlayer-generate/commit/22c5967a7c8ebbada61cfda13cf1c28577cd08de))
* say when a secret path is refused (opensrm-gf7sq) ([8c84b19](https://github.com/rsionnach/nthlayer-generate/commit/8c84b195bf29d8e01768880e0e8915b65219bba4))

## [7.2.8](https://github.com/rsionnach/nthlayer-generate/compare/v7.2.7...v7.2.8) (2026-12-30)


### Bug Fixes

* keep credentials when their file is unreadable (opensrm-att4) ([77dc191](https://github.com/rsionnach/nthlayer-generate/commit/77dc1918649bc7f85f9c348adec8586054dc5e58))
* keep settings NthLayer does not read on save (opensrm-att4) ([58113d8](https://github.com/rsionnach/nthlayer-generate/commit/58113d824c29bd9bd9ce411e4af020376d5ebc6b))
* report files that are not UTF-8 or cannot be read (opensrm-att4) ([ed2152f](https://github.com/rsionnach/nthlayer-generate/commit/ed2152f3e3be8c8098d6d78326a68e5a85ba1af1))


### Documentation

* say which config keys a save keeps (opensrm-att4) ([046569d](https://github.com/rsionnach/nthlayer-generate/commit/046569d57e129d5d52545fa5f1521a86823f7488))

## [7.2.7](https://github.com/rsionnach/nthlayer-generate/compare/v7.2.6...v7.2.7) (2026-12-29)


### Bug Fixes

* show each dashboard panel's unit (opensrm-v5t1) ([9a3a46e](https://github.com/rsionnach/nthlayer-generate/commit/9a3a46eb1ea1f49587729c52cc9128a60abe0274))

## [7.2.6](https://github.com/rsionnach/nthlayer-generate/compare/v7.2.5...v7.2.6) (2026-12-29)


### Bug Fixes

* notify for short-lived alerts at any tier (opensrm-um1ie) ([0fdb578](https://github.com/rsionnach/nthlayer-generate/commit/0fdb578055755ef7ea72763b4920e923a796e4b0))


### Documentation

* say how repeat alerts are sent (opensrm-um1ie) ([14aa2a8](https://github.com/rsionnach/nthlayer-generate/commit/14aa2a8266d73c4bd4cc2e34affd3a5f8c7b9795))
* say who gets an alertmanager.yaml (opensrm-1hglg) ([18e40be](https://github.com/rsionnach/nthlayer-generate/commit/18e40be4c6b85d223caa3764b2585f53ddc502ce))

## [7.2.5](https://github.com/rsionnach/nthlayer-generate/compare/v7.2.4...v7.2.5) (2026-12-28)


### Bug Fixes

* let short-lived alerts fire (opensrm-ktdq) ([d2b8503](https://github.com/rsionnach/nthlayer-generate/commit/d2b85035dc76966c80c3f4fa7fa88ebab6c062c4))


### Documentation

* say what the short-lived alerts need (opensrm-ktdq) ([6699e9b](https://github.com/rsionnach/nthlayer-generate/commit/6699e9bdeebeced7a515bcbd6169ec948c440518))

## [7.2.4](https://github.com/rsionnach/nthlayer-generate/compare/v7.2.3...v7.2.4) (2026-12-28)


### Bug Fixes

* load an alert template that has no rules (opensrm-8qdb) ([811a037](https://github.com/rsionnach/nthlayer-generate/commit/811a0372c54e6a40b049030cb9e44319d6e715ad))
* refresh the alert templates from upstream (opensrm-yaos) ([9bfe65e](https://github.com/rsionnach/nthlayer-generate/commit/9bfe65e193e20953dc429d52020381705f0c9218))


### Documentation

* say which alert names the refresh changes (opensrm-zvnl) ([c52dc14](https://github.com/rsionnach/nthlayer-generate/commit/c52dc148ad72cb234bb9c2a7cfc19d8f44e1dbc5))

## [7.2.3](https://github.com/rsionnach/nthlayer-generate/compare/v7.2.2...v7.2.3) (2026-12-27)


### Bug Fixes

* count alerts per technology in the combined summary (opensrm-hn65) ([14bbe13](https://github.com/rsionnach/nthlayer-generate/commit/14bbe1351bc0de09b69793895d64711df4ce99aa))
* print apply's errors whole (opensrm-neag) ([18e6b35](https://github.com/rsionnach/nthlayer-generate/commit/18e6b35196a5957cfe4ff758be56a0f6709afac2))
* print paths and errors as text, not markup (opensrm-oans) ([f798f19](https://github.com/rsionnach/nthlayer-generate/commit/f798f1942331ba871da1ceb9e008d2e761a849f2))


### Documentation

* say what ux.literal() is for (opensrm-3lqj) ([b9d5dce](https://github.com/rsionnach/nthlayer-generate/commit/b9d5dce18009b1004c5a85a10b343cee8b7c5d1a))

## [7.2.2](https://github.com/rsionnach/nthlayer-generate/compare/v7.2.1...v7.2.2) (2026-12-27)


### Bug Fixes

* load errors name --ref-root, no traceback (opensrm-monp) ([efafbd1](https://github.com/rsionnach/nthlayer-generate/commit/efafbd169fa304343f048902905e602804710379))
* migrate-manifest dry run keeps stdout clean (opensrm-8w5q) ([4982862](https://github.com/rsionnach/nthlayer-generate/commit/4982862abbdaa4a93d1a1cd8d73fe058aad8f542))
* plan's apply command runs when pasted (opensrm-nv2k) ([2e39bc5](https://github.com/rsionnach/nthlayer-generate/commit/2e39bc57d3e351deb46e2643a9616c655e41c5bc))
* simulate names what it left out (opensrm-e2rd) ([8ff193d](https://github.com/rsionnach/nthlayer-generate/commit/8ff193d753d738395e7437085bae81ad4d89c971))
* validate says why a key is refused (opensrm-kv5y) ([f5d5661](https://github.com/rsionnach/nthlayer-generate/commit/f5d5661968ad7cb05d04f4396263d07e226d043d))

## [7.2.1](https://github.com/rsionnach/nthlayer-generate/compare/v7.2.0...v7.2.1) (2026-12-27)


### Bug Fixes

* validate against the revised v2 schema (opensrm-en0g) ([67eaf41](https://github.com/rsionnach/nthlayer-generate/commit/67eaf41e5baa98b281f3aa47618e73fc7be0fafa))

## [7.2.0](https://github.com/rsionnach/nthlayer-generate/compare/v7.1.2...v7.2.0) (2026-12-26)


### Features

* every manifest command takes --ref-root (opensrm-8znm) ([1f59443](https://github.com/rsionnach/nthlayer-generate/commit/1f59443280e814d4e757fa1fdade7616e9ada982))


### Bug Fixes

* migrate-manifest previews ref warnings (opensrm-xsz2) ([467a475](https://github.com/rsionnach/nthlayer-generate/commit/467a4758560ec571220482a6f147ebd312b70cff))


### Documentation

* say which manifests --ref-root covers (opensrm-0i7a) ([d6d2710](https://github.com/rsionnach/nthlayer-generate/commit/d6d2710c15b4469e06f3eeac1c3e0bc01bbbfe6c))

## [7.1.2](https://github.com/rsionnach/nthlayer-generate/compare/v7.1.1...v7.1.2) (2026-12-26)


### Documentation

* _names_a_bead's docstring and order (opensrm-m71q) ([38a2411](https://github.com/rsionnach/nthlayer-generate/commit/38a24118ca587673f8ad9252044d7a755c3efd00))
* TODOs naming closed beads become notes (opensrm-wr76) ([14032c4](https://github.com/rsionnach/nthlayer-generate/commit/14032c4a4d7db53a6b43bbaa67ff3c44de3181c2))

## [7.1.1](https://github.com/rsionnach/nthlayer-generate/compare/v7.1.0...v7.1.1) (2026-12-25)


### Bug Fixes

* Sloth's own-query error query as the rules write it (opensrm-eu7f) ([260bb12](https://github.com/rsionnach/nthlayer-generate/commit/260bb12fa4955a4d0790a31d745ff6a81e5a5e7f))


### Code Refactoring

* Sloth and the recording rules share core/slo_queries (opensrm-g6je) ([68e50b8](https://github.com/rsionnach/nthlayer-generate/commit/68e50b8bb30c3f52389bc5d560f5cf83d15cc8cf))
* the 5m service rules use the shared selectors (opensrm-0hl8) ([60ea542](https://github.com/rsionnach/nthlayer-generate/commit/60ea54207e6d618deb19ea12eda38e0d2f5b42d8))

## [7.1.0](https://github.com/rsionnach/nthlayer-generate/compare/v7.0.9...v7.1.0) (2026-12-24)


### Features

* validate checks v2 files against the spec schema (opensrm-t1hm) ([3f9901a](https://github.com/rsionnach/nthlayer-generate/commit/3f9901a5abf9a95b2a3d6944514a0fa501a08e4c))
* validate-slo checks the canned series (opensrm-ay7d) ([2ed785a](https://github.com/rsionnach/nthlayer-generate/commit/2ed785a178f542d6b39353891cab0b1084b798d3))


### Documentation

* validate's check list and source comment (opensrm-8cu1) ([9dee83c](https://github.com/rsionnach/nthlayer-generate/commit/9dee83cc66f61ae877a6d62337d858d47f2b132b))

## [7.0.9](https://github.com/rsionnach/nthlayer-generate/compare/v7.0.8...v7.0.9) (2026-12-24)


### Bug Fixes

* a typed v2 dependency is refused, not honoured (opensrm-8jm7) ([2717a45](https://github.com/rsionnach/nthlayer-generate/commit/2717a4573e70e0f3fe661dd89a33a4d736a4aac6))
* generate-alerts prints its banner once (opensrm-ql8y) ([e34bbef](https://github.com/rsionnach/nthlayer-generate/commit/e34bbef3963a895abe3de066d86e343338da2786))


### Code Refactoring

* remove is_valid_team, which nothing calls (opensrm-jg3f) ([4ff7413](https://github.com/rsionnach/nthlayer-generate/commit/4ff74134b3d930151a7a82cd4704db237522b9e5))


### Documentation

* comments match the refused v2 dependency type (opensrm-rtnq) ([fee8bc5](https://github.com/rsionnach/nthlayer-generate/commit/fee8bc5a6abcd6f75e11f7c39acced7d5f86e365))

## [7.0.8](https://github.com/rsionnach/nthlayer-generate/compare/v7.0.7...v7.0.8) (2026-12-23)


### Bug Fixes

* migrate's v2 warnings give v2 reasons (opensrm-zwvy) ([2feab05](https://github.com/rsionnach/nthlayer-generate/commit/2feab05cf3e53d352d7cec0259e494a06a6cb455))
* setup writes an opensrm v2 manifest (opensrm-uoue) ([d89445f](https://github.com/rsionnach/nthlayer-generate/commit/d89445f50fbce82fb933978ed10c7420714a0c1e))


### Documentation

* setup and migrate comments match the v2 path (opensrm-ydxj) ([447eb82](https://github.com/rsionnach/nthlayer-generate/commit/447eb82e06cae8b1a3f0557d6bda845b4074877f))

## [7.0.7](https://github.com/rsionnach/nthlayer-generate/compare/v7.0.6...v7.0.7) (2026-12-23)


### Bug Fixes

* init writes an opensrm v2 manifest (opensrm-hzc3) ([c812fc6](https://github.com/rsionnach/nthlayer-generate/commit/c812fc69e49fc610cae318113cf282a2e68e8f3d))
* migrate writes an opensrm v2 manifest (opensrm-h2zs) ([e14fa6e](https://github.com/rsionnach/nthlayer-generate/commit/e14fa6e8fff01d6185549be5a7880cf26783463b))
* report a PagerDuty resource as not carried (opensrm-h2zs) ([efe6596](https://github.com/rsionnach/nthlayer-generate/commit/efe65965dd5fba3b3a12c5eeebe7f4d56ea92505))

## [7.0.6](https://github.com/rsionnach/nthlayer-generate/compare/v7.0.5...v7.0.6) (2026-12-23)


### Bug Fixes

* CLI output that printed the wrong thing (opensrm-pjs8) ([be9e65b](https://github.com/rsionnach/nthlayer-generate/commit/be9e65bea0ddda2d874d0b094ec40f24e58152fb))
* fold in the gate's advisory notes (opensrm-gxgo) ([d3fdaeb](https://github.com/rsionnach/nthlayer-generate/commit/d3fdaebfeb35f074aa4f42305f8089c4c844c3e1))
* generate-slo offers only sloth; alerts tip says why (opensrm-0khv) ([92bcf19](https://github.com/rsionnach/nthlayer-generate/commit/92bcf19c47b77c53e3db375ed54c8579c701ca69))

## [7.0.5](https://github.com/rsionnach/nthlayer-generate/compare/v7.0.4...v7.0.5) (2026-12-23)


### Bug Fixes

* count panels, not row headers, in the report (opensrm-2xcb) ([e739316](https://github.com/rsionnach/nthlayer-generate/commit/e739316fca93684a2c0a8a344a3781124da0babd))
* generate-dashboard reports the built panels (opensrm-l0xo) ([69dd21c](https://github.com/rsionnach/nthlayer-generate/commit/69dd21ce5be8c2f9ea2cc4e7738524c114f32b00))
* manifest alerts carry the manifest's runbook (opensrm-eti7) ([cd6cc4b](https://github.com/rsionnach/nthlayer-generate/commit/cd6cc4b8373515abb05cec28128ea6c21bfbd73c))
* the Backstage dashboard link opens the built UID (opensrm-u9z8) ([1745943](https://github.com/rsionnach/nthlayer-generate/commit/1745943662f9119c1b6cfa42669dea6d55e0ba72))

## [7.0.4](https://github.com/rsionnach/nthlayer-generate/compare/v7.0.3...v7.0.4) (2026-12-23)


### Bug Fixes

* a v2 resource dependency is not an API (opensrm-fyo4.2) ([3b48646](https://github.com/rsionnach/nthlayer-generate/commit/3b4864697923068df25ab829f3ebb33b7f948a2c))


### Documentation

* name the leftover-type test for what it pins (opensrm-fyo4.2) ([38c9ce7](https://github.com/rsionnach/nthlayer-generate/commit/38c9ce77901bae72726f314308508eaa957da4d4))

## [7.0.3](https://github.com/rsionnach/nthlayer-generate/compare/v7.0.2...v7.0.3) (2026-12-22)


### Bug Fixes

* adopt core's floor-tag script and canary (opensrm-nzs2.6) ([9027952](https://github.com/rsionnach/nthlayer-generate/commit/9027952ef75dbc8f00e1525fd4b12d4067fc6cfd))
* canary type-checks common main, names its steps (opensrm-nzs2.6) ([a93827f](https://github.com/rsionnach/nthlayer-generate/commit/a93827ff38c2cee23f7c0fb34b7fc9e212be6d9a))
* CI tests the declared common floor, add canary (opensrm-nzs2.6) ([2317f53](https://github.com/rsionnach/nthlayer-generate/commit/2317f53cfabcb849bdfebd8d7eae4dded10b91d4))


### Documentation

* drop the last PyPI-resolution notes (opensrm-nzs2.6) ([ef172d0](https://github.com/rsionnach/nthlayer-generate/commit/ef172d0bcc364a3734dd3e90b124d792d9ea579e))

## [7.0.2](https://github.com/rsionnach/nthlayer-generate/compare/v7.0.1...v7.0.2) (2026-12-22)


### Bug Fixes

* keep orchestrator force kwarg, document --ref-root (opensrm-vuxm) ([b3890d8](https://github.com/rsionnach/nthlayer-generate/commit/b3890d8a25dcd9fbcbc9d214b11e8ef94277fb59))
* v2 load root, plan panel count, apply errors (opensrm-vuxm) ([3543cb5](https://github.com/rsionnach/nthlayer-generate/commit/3543cb54474abb0722e5a14aa257c10bfc2d16f1))

## [7.0.1](https://github.com/rsionnach/nthlayer-generate/compare/v7.0.0...v7.0.1) (2026-12-22)


### Bug Fixes

* apply --push-ruler pushes recording rules too (opensrm-pm33) ([5f406b2](https://github.com/rsionnach/nthlayer-generate/commit/5f406b200e9b026a35a198759ecf1aaedf193c4b))

## [7.0.0](https://github.com/rsionnach/nthlayer-generate/compare/v6.0.2...v7.0.0) (2026-12-22)


### ⚠ BREAKING CHANGES

* validate-spec, validate-slo, alerts evaluate, slo collect, slo list and lint now exit nonzero when they checked nothing (no legacy spec, no measurements, no Prometheus URL, no data, no rule files). alerts evaluate drops --prometheus-url, --dry-run and --no-notify; alerts test drops --prometheus-url and --no-notify.

### Bug Fixes

* check commands fail when they checked nothing (opensrm-qcoj) ([316c515](https://github.com/rsionnach/nthlayer-generate/commit/316c515d8c8a1ff7cbb1e2a7b4c667e5e8593557))

## [6.0.2](https://github.com/rsionnach/nthlayer-generate/compare/v6.0.1...v6.0.2) (2026-12-21)


### Bug Fixes

* ownership details read the legacy label key too · opensrm-y7u9 ([8642fca](https://github.com/rsionnach/nthlayer-generate/commit/8642fca29594da8900ae6cade3728cdf4ddabb1b))
* ownership passes generate's providers to common · opensrm-y7u9 ([4d1df7f](https://github.com/rsionnach/nthlayer-generate/commit/4d1df7fb67fa151e9b81d9dace10c8280774bae2))


### Documentation

* fold advisory notes into ownership · opensrm-y7u9 ([4239cbe](https://github.com/rsionnach/nthlayer-generate/commit/4239cbe1aa2320151070ea1ec1ec484023cb140f))

## [6.0.1](https://github.com/rsionnach/nthlayer-generate/compare/v6.0.0...v6.0.1) (2026-12-21)


### Bug Fixes

* report a failed Grafana push as the push's (opensrm-oahe) ([7baa0c7](https://github.com/rsionnach/nthlayer-generate/commit/7baa0c7ca33a54b33d5b3fa9a79ed4b0736a844a))
* SLO panels plot the SLO's recorded series (opensrm-z3lx) ([da13e54](https://github.com/rsionnach/nthlayer-generate/commit/da13e54966e4fcc13200299841950d96cf445cf7))

## [6.0.0](https://github.com/rsionnach/nthlayer-generate/compare/v5.0.17...v6.0.0) (2026-12-21)


### ⚠ BREAKING CHANGES

* `apply` exits 1 when anything it was asked to do did not happen: a generator that fails, an `--only` type the manifest does not produce, a metric-discovery error, or a `--push-grafana`, `--push-ruler` or `--lint` that could not run. These used to print a warning and exit 0. A pipeline that relied on that now fails; drop the flag (or the `--only` type) that asks for what cannot happen.

### Features

* apply fails when requested work did not happen (opensrm-env3) ([32d3c60](https://github.com/rsionnach/nthlayer-generate/commit/32d3c60847e753320bbd8bc86928f18279ae876a))


### Bug Fixes

* pint gets an absolute path; smoke uv run (opensrm-env3) ([b1d385d](https://github.com/rsionnach/nthlayer-generate/commit/b1d385ddc97287be9a3b33962c4565020bd42cd0))

## [5.0.17](https://github.com/rsionnach/nthlayer-generate/compare/v5.0.16...v5.0.17) (2026-12-21)


### Bug Fixes

* ship templates and schema in the wheel (opensrm-ekx5) ([7d649a7](https://github.com/rsionnach/nthlayer-generate/commit/7d649a78f50fdf4a1deae97bf01706da13658ceb))

## [5.0.16](https://github.com/rsionnach/nthlayer-generate/compare/v5.0.15...v5.0.16) (2026-12-20)


### Bug Fixes

* skip canned availability/error_rate rules beside own queries (opensrm-x9cl) ([25127d0](https://github.com/rsionnach/nthlayer-generate/commit/25127d0fc4b362f35d694d318005574a3ee1438d))


### Code Refactoring

* fold in advisory notes (opensrm-x9cl) ([a5394b2](https://github.com/rsionnach/nthlayer-generate/commit/a5394b292036c5770e29d3132913ea55cc015aa9))


### Documentation

* README notes canned series gone for own-query SLOs (opensrm-x9cl) ([ca73348](https://github.com/rsionnach/nthlayer-generate/commit/ca73348a9c847c5edeed05cec155b4188f957193))

## [5.0.15](https://github.com/rsionnach/nthlayer-generate/compare/v5.0.14...v5.0.15) (2026-12-20)


### Bug Fixes

* **deps:** release with the nthlayer-common 6.0.0 floor · opensrm-wb6v.6 ([bb94e04](https://github.com/rsionnach/nthlayer-generate/commit/bb94e0418f74633c333fa6def7e0d771508bc130))


### Documentation

* fold advisory notes into the floor comments · opensrm-wb6v.6 ([87da70b](https://github.com/rsionnach/nthlayer-generate/commit/87da70be714bdd115444a7f66472c9dd1205938b))

## [5.0.14](https://github.com/rsionnach/nthlayer-generate/compare/v5.0.13...v5.0.14) (2026-12-19)


### Bug Fixes

* alert pipeline leaves judgment SLOs out (opensrm-krwu) ([cea5536](https://github.com/rsionnach/nthlayer-generate/commit/cea55362ba91cd6339ec1212a4eae732b200e0a3))


### Documentation

* alerts evaluate says which SLOs get a budget (opensrm-krwu) ([50da24d](https://github.com/rsionnach/nthlayer-generate/commit/50da24deb610c541628174e300be783d1e7488a0))

## [5.0.13](https://github.com/rsionnach/nthlayer-generate/compare/v5.0.12...v5.0.13) (2026-12-19)


### Code Refactoring

* advisory notes folded in · opensrm-hqks ([17c7423](https://github.com/rsionnach/nthlayer-generate/commit/17c742373d47dd4c488339d7f0229bfe8800febc))
* one error-query classifier, sloth tidy-ups · opensrm-hqks ([53a80d3](https://github.com/rsionnach/nthlayer-generate/commit/53a80d3e59fcd0a397c96139529302db42af57c5))

## [5.0.12](https://github.com/rsionnach/nthlayer-generate/compare/v5.0.11...v5.0.12) (2026-12-19)


### Bug Fixes

* a Prometheus URL httpx cannot parse is logged · opensrm-9yjt ([8b31d9e](https://github.com/rsionnach/nthlayer-generate/commit/8b31d9ee9308ba66b167454134dfa4ae546f77f8))
* narrow service-attribute excepts to dependency errors · opensrm-9yjt ([7c4dc53](https://github.com/rsionnach/nthlayer-generate/commit/7c4dc539bd182cd505af2b8e016eed0c53a5670e))
* wrong-shape replies and credential refresh are logged · opensrm-9yjt ([5aec8e2](https://github.com/rsionnach/nthlayer-generate/commit/5aec8e2396830a3f71d7c7ea7fd919ddb0e063f3))


### Code Refactoring

* advisory notes folded in · opensrm-7tnc ([020f70a](https://github.com/rsionnach/nthlayer-generate/commit/020f70a85bd77f407e711d835504b3fdf49de524))

## [5.0.11](https://github.com/rsionnach/nthlayer-generate/compare/v5.0.10...v5.0.11) (2026-12-19)


### Bug Fixes

* keep per-dependency alert lines in the summary · opensrm-bof2 ([22719ef](https://github.com/rsionnach/nthlayer-generate/commit/22719ef7b3b6a18f9f3323724c0af0d3312c961e))
* show judgment_type for judgment SLOs · opensrm-l6tx ([f1a9d0b](https://github.com/rsionnach/nthlayer-generate/commit/f1a9d0bb7ff23f8e951d54c19221f5e51603fe5e))
* units note only under a Duration bound with a rule · opensrm-bof2 ([cf8e89b](https://github.com/rsionnach/nthlayer-generate/commit/cf8e89b2e06384526bffe403cf4955e59bc20483))
* wo62.2 excellence follow-ups · opensrm-bof2 ([278693f](https://github.com/rsionnach/nthlayer-generate/commit/278693f06aaa64e998394057048d133a5268a8e5))


### Code Refactoring

* advisory clarity notes folded in · opensrm-yy91 ([4d96091](https://github.com/rsionnach/nthlayer-generate/commit/4d96091ecdc3c1cbac6f82b04de8915f8ea16d48))

## [5.0.10](https://github.com/rsionnach/nthlayer-generate/compare/v5.0.9...v5.0.10) (2026-12-19)


### Bug Fixes

* report caught exceptions the code falls through on · opensrm-3eee ([9308319](https://github.com/rsionnach/nthlayer-generate/commit/930831929de37017155d7738576a6da28685accb))

## [5.0.9](https://github.com/rsionnach/nthlayer-generate/compare/v5.0.8...v5.0.9) (2026-12-18)


### Code Refactoring

* YAML scalar helpers move to cli/_yaml.py (opensrm-d5ce) ([1f5822e](https://github.com/rsionnach/nthlayer-generate/commit/1f5822eb129f0505bec9ccb0f679fd94b03186b1))


### Documentation

* advisory note folded in before the verdict · opensrm-d5ce ([f1fd528](https://github.com/rsionnach/nthlayer-generate/commit/f1fd528889459853c7b8cdd4cbac6c5fdea3dee3))
* advisory notes folded in before the verdict · opensrm-jqn0 ([4cb8dbc](https://github.com/rsionnach/nthlayer-generate/commit/4cb8dbc85e777eec09193a01e9ab77efd0132223))

## [5.0.8](https://github.com/rsionnach/nthlayer-generate/compare/v5.0.7...v5.0.8) (2026-12-18)


### Bug Fixes

* simulate finds the availability SLO by kind (opensrm-wdhy) ([3be5564](https://github.com/rsionnach/nthlayer-generate/commit/3be5564a070226263533a9ef3758abb594fcee87))


### Documentation

* simulate refuses a target of 100% or more (opensrm-wdhy) ([ca2492e](https://github.com/rsionnach/nthlayer-generate/commit/ca2492e10044f1fb1e2cd707467d4e03e1e80713))

## [5.0.7](https://github.com/rsionnach/nthlayer-generate/compare/v5.0.6...v5.0.7) (2026-12-18)


### Bug Fixes

* log skipped error budgets at info (opensrm-5ojq) ([0869cbd](https://github.com/rsionnach/nthlayer-generate/commit/0869cbd14d89001c1892690f5dda7b78f4aa68d2))
* scans report files they cannot classify (opensrm-3435) ([5968759](https://github.com/rsionnach/nthlayer-generate/commit/596875940bd33f4e4ecc5078abf8a18306fcf401))


### Code Refactoring

* drop load-boundary AttributeError catches (opensrm-wo62.4.29) ([908195c](https://github.com/rsionnach/nthlayer-generate/commit/908195c176e5ae3cb70a62bd7e694a4a79c390fb))


### Documentation

* fold in advisory notes (opensrm-90xp.3) ([158a4dd](https://github.com/rsionnach/nthlayer-generate/commit/158a4dddc4c7cb86ef4a4eeefda5371f605ba280))

## [5.0.6](https://github.com/rsionnach/nthlayer-generate/compare/v5.0.5...v5.0.6) (2026-12-18)


### Bug Fixes

* config saves report failure and never truncate (opensrm-qc4c) ([284328e](https://github.com/rsionnach/nthlayer-generate/commit/284328e468e4b504afb7c338055bc7208a108a21))
* init reports a symlink it cannot follow (opensrm-wqzn) ([8f0a720](https://github.com/rsionnach/nthlayer-generate/commit/8f0a72069cb134e361402548287176ef01fcf3cc))
* setup says a secret is stored when only 0600 fails (opensrm-820z) ([bd3e5e8](https://github.com/rsionnach/nthlayer-generate/commit/bd3e5e8ac2915b6fbe6817f0370b432beadce7be))

## [5.0.5](https://github.com/rsionnach/nthlayer-generate/compare/v5.0.4...v5.0.5) (2026-12-18)


### Bug Fixes

* migrate-manifest writes targets without float noise (opensrm-18uw) ([4752db9](https://github.com/rsionnach/nthlayer-generate/commit/4752db9a5df561eb4a45be56160bf7301349a911))
* no HTTP overview panels without HTTP data (opensrm-svrf) ([c8799ae](https://github.com/rsionnach/nthlayer-generate/commit/c8799aea4cef1d9867634c1ee594c127a97dc50a))
* no threshold latency rules beside own queries (opensrm-lkfh) ([d6ec53d](https://github.com/rsionnach/nthlayer-generate/commit/d6ec53d3241e8aa303ce4b2951035e8e28fa956b))


### Code Refactoring

* name migrate-manifest ref placement internals (opensrm-48vm) ([f9b0234](https://github.com/rsionnach/nthlayer-generate/commit/f9b0234f29b476f20bb1b2e79b54b7253809cce3))

## [5.0.4](https://github.com/rsionnach/nthlayer-generate/compare/v5.0.3...v5.0.4) (2026-12-17)


### Bug Fixes

* latency goldens use the annotated bound · opensrm-8jpp ([bbca66a](https://github.com/rsionnach/nthlayer-generate/commit/bbca66aad75dabcd3f1f089bc0b85194739c00ca))


### Documentation

* fold advisory clarity and excellence notes · opensrm-8jpp ([824f3ec](https://github.com/rsionnach/nthlayer-generate/commit/824f3eca27943fae571d4e443462976205b6ee56))

## [5.0.3](https://github.com/rsionnach/nthlayer-generate/compare/v5.0.2...v5.0.3) (2026-12-16)


### Bug Fixes

* migrate-manifest climb warning advises moving the OpenSLO file or the output, not a ref root generate cannot set (opensrm-rp5r) ([054b75e](https://github.com/rsionnach/nthlayer-generate/commit/054b75e798fe213fa8942ca17e9ee11b854e055a))
* migrate-manifest climb warning advises moving the OpenSLO file or the output, not a ref root generate cannot set (opensrm-rp5r) ([60a051e](https://github.com/rsionnach/nthlayer-generate/commit/60a051e7b7f8ab165f9e02661b1d591e57878524))
* migrate-manifest climb warning advises moving the OpenSLO file or the output, not a ref root generate cannot set (opensrm-rp5r) ([7993167](https://github.com/rsionnach/nthlayer-generate/commit/79931675c9e8dc9782c94c1977136032017c70fc))

## [5.0.2](https://github.com/rsionnach/nthlayer-generate/compare/v5.0.1...v5.0.2) (2026-12-15)


### Bug Fixes

* migrate-manifest writes absolute openslo refs relative to the output; adopt nthlayer-common 5.22.0 judgment SLO items (opensrm-vwwd) ([10a4db2](https://github.com/rsionnach/nthlayer-generate/commit/10a4db2aca2debb2d441b91d033b31e5eb45c211))
* reversal_rate rules build from common's ratio contract (opensrm-wo62.3) ([2785edc](https://github.com/rsionnach/nthlayer-generate/commit/2785edc8453c6867f3164a2bac7160115cec49d4))
* v2 judgment ratio target label is the declared ceiling (opensrm-s7y3) ([0396e63](https://github.com/rsionnach/nthlayer-generate/commit/0396e630c2e108871d8980c06efdfc4c12ece9a4))

## [5.0.1](https://github.com/rsionnach/nthlayer-generate/compare/v5.0.0...v5.0.1) (2026-12-08)


### Bug Fixes

* Sloth leaves out every SLO the recording rules give no budget (opensrm-h66s) ([4dba31d](https://github.com/rsionnach/nthlayer-generate/commit/4dba31d0c40e93a528b9a71c9d48d2cbe1332811))


### Code Refactoring

* judgment series names come from common (opensrm-l3rp) ([da0b77e](https://github.com/rsionnach/nthlayer-generate/commit/da0b77e55f32fcd954e7c9a8bcdb3a8cb4278012))
* one public Sloth skip rule for loop and plan (opensrm-7i75) ([9240b86](https://github.com/rsionnach/nthlayer-generate/commit/9240b86320aefa328ce4c91624bf48cd9cf1614f))


### Documentation

* name the common exports workers reads (opensrm-l3rp) ([c8e96d8](https://github.com/rsionnach/nthlayer-generate/commit/c8e96d8b4fbbe3c31b27e87be09ed0cc2c76216b))

## [5.0.0](https://github.com/rsionnach/nthlayer-generate/compare/v4.2.0...v5.0.0) (2026-12-02)


### ⚠ BREAKING CHANGES

* operators must export the nthlayer_* series; the judgment rules no longer read ai_gate_decisions_total (except high_confidence_failure), ai_gate_confidence_score, ai_gate_calibration_error, ai_gate_calibration_brier or ai_gate_feedback_latency_seconds.

### Features

* judgment rules read §4.5 nthlayer_* series (opensrm-wo62.3.1) ([faa10b5](https://github.com/rsionnach/nthlayer-generate/commit/faa10b56eb2debf51696b8b204878b2d18a808b1))


### Bug Fixes

* a group with no good events counts as all bad (opensrm-2no9) ([6a81fe6](https://github.com/rsionnach/nthlayer-generate/commit/6a81fe60840c9afc68a2050753a9b2b7742a8817))
* a scalar side is not a good/total ratio (opensrm-2no9) ([f550d10](https://github.com/rsionnach/nthlayer-generate/commit/f550d1099cf5bc1eca5e498f13cfbf786ad42936))
* a trailing comment cannot swallow the Sloth error query (opensrm-2no9) ([fcdab42](https://github.com/rsionnach/nthlayer-generate/commit/fcdab42348675f7eb51c7dbca193f8d6209c4de4))
* an operator outside the division is not a good/total split (opensrm-2no9) ([7e4a252](https://github.com/rsionnach/nthlayer-generate/commit/7e4a252045cb4495a220e697d8261f1cabb04c3e))
* backtick strings take no escapes in _top_level (opensrm-7wzp) ([0518c23](https://github.com/rsionnach/nthlayer-generate/commit/0518c235d032d2bd1404ae38d71ecc177020711a))
* comment-safe total query; pin untested guards (opensrm-2no9) ([52504c6](https://github.com/rsionnach/nthlayer-generate/commit/52504c6d19a97f1fedb813f10dc8749f2749bc72))
* give Sloth the canned series for SLOs with no query (opensrm-u8l4) ([fd01d57](https://github.com/rsionnach/nthlayer-generate/commit/fd01d571332a5b73b4ba29dd8c0f7f20414a29fd))
* ignore code!~ in comments and strings for the warning (opensrm-7wzp) ([55c5353](https://github.com/rsionnach/nthlayer-generate/commit/55c535340ccfce471550efce6f8fbc3da2e35dc7))
* keep _comment_safe to the good/total split (opensrm-2no9) ([db7b1e9](https://github.com/rsionnach/nthlayer-generate/commit/db7b1e99edf70ab8093589f1af5c4044166e4ebe))
* leave judgment SLOs out of Sloth's canned events (opensrm-u8l4) ([cd1fe90](https://github.com/rsionnach/nthlayer-generate/commit/cd1fe90df0910d83d04130b9351efb37213bb765))
* read a scalar side without comments or spacing (opensrm-2no9) ([8d5ec11](https://github.com/rsionnach/nthlayer-generate/commit/8d5ec1160ac3f3aad483b516b22968b1aded944e))
* require nthlayer-common 5.13.0 (opensrm-wnub) ([6358ca0](https://github.com/rsionnach/nthlayer-generate/commit/6358ca092f5516f2a2c971e81a0a4013d7f1b897))
* require nthlayer-common 5.13.1 (opensrm-b9m8) ([4327927](https://github.com/rsionnach/nthlayer-generate/commit/4327927ca76bde82a7f7f08530b9bf685b1c6b4a))
* Sloth error queries count the bad events (opensrm-2no9) ([70b9095](https://github.com/rsionnach/nthlayer-generate/commit/70b909564bebac39c711d908d8ca06ed78f92fdd))
* treat a blank indicator query as none for Sloth (opensrm-u8l4) ([1187224](https://github.com/rsionnach/nthlayer-generate/commit/11872242490313f8126610dd787acb24974e2706))
* warn of the numerator only on the indicator path (opensrm-u8l4) ([174fd3d](https://github.com/rsionnach/nthlayer-generate/commit/174fd3d5a1826ebefef97a019f75eb25e7371f67))
* warn when code!~ is only in the total (opensrm-7wzp) ([891cdc7](https://github.com/rsionnach/nthlayer-generate/commit/891cdc7f6f1ec9caa2ffa835e06dd50c2fdd91d2))
* warn when sloth's error query is the numerator (opensrm-7wzp) ([a0c8c75](https://github.com/rsionnach/nthlayer-generate/commit/a0c8c75fd5364d7c26d21a6582b22da3a384b0a3))
* zero-fill good only when it has no series (opensrm-2no9) ([91d0bd4](https://github.com/rsionnach/nthlayer-generate/commit/91d0bd46331ffcb5a44f7f4061ec8b828165626e))


### Documentation

* Sloth error-query comments say what the code does (opensrm-2no9) ([f3b9e86](https://github.com/rsionnach/nthlayer-generate/commit/f3b9e86f7625764585e8c5c63486615f3c1cfe95))

## [4.2.0](https://github.com/rsionnach/nthlayer-generate/compare/v4.1.0...v4.2.0) (2026-11-28)


### Features

* one SLONotEvaluable alert per SLO with a recorded value (opensrm-r0bx) ([b1d6f40](https://github.com/rsionnach/nthlayer-generate/commit/b1d6f40978632bc5c603e7b74ee1cff94cf83445))


### Bug Fixes

* a ratio with nothing to divide by is absent, not NaN (opensrm-r0bx) ([03e3f12](https://github.com/rsionnach/nthlayer-generate/commit/03e3f12e0a3d5c2689b56dc45286c69a05147570))
* a saved config loads back with its profiles (opensrm-p520) ([da45c8e](https://github.com/rsionnach/nthlayer-generate/commit/da45c8ec76d6f5b9f669532b202b441030da51cd))
* canned latency SLOs get a ratio and an error budget (opensrm-r0bx) ([7a77fc2](https://github.com/rsionnach/nthlayer-generate/commit/7a77fc2b367ba6f558778906f56bb4d8cb2705ca))
* config set keeps other sections, rejects bad keys (opensrm-bkgi) ([4b65847](https://github.com/rsionnach/nthlayer-generate/commit/4b65847482602df29ebdaddbee2c75cf20277358))
* init creates the manifest atomically (opensrm-may6) ([5b0b580](https://github.com/rsionnach/nthlayer-generate/commit/5b0b580b2cf115689e3e67402b9aab16bb972d8f))
* migrate writes a latency SLO's bound (opensrm-wo62.4.9) ([a87e77a](https://github.com/rsionnach/nthlayer-generate/commit/a87e77a8da1c570b9a289fda2bf4220ad1bfab11))
* read and write text as UTF-8 across the package (opensrm-may6) ([ff183dc](https://github.com/rsionnach/nthlayer-generate/commit/ff183dc1c587d5fb5a6adae31f914c1eb2787b66))
* report a registry manifest that does not load (opensrm-ohs1) ([93907f4](https://github.com/rsionnach/nthlayer-generate/commit/93907f405cef84b9196840bb2bade69c7f6f92c2))
* report an unusable config or output directory (opensrm-mnzi) ([e9de318](https://github.com/rsionnach/nthlayer-generate/commit/e9de318dd80bd368efa5e95a81c73a4fcfeb9c8c))
* require nthlayer-common 5.12.1 and re-pin goldens (opensrm-wo62.4.25) ([99d55a4](https://github.com/rsionnach/nthlayer-generate/commit/99d55a44c4063943ac7c2146faffe1b656c4a0c2))
* require nthlayer-common 5.12.1 and re-pin goldens (opensrm-wo62.4.25) ([9b894ba](https://github.com/rsionnach/nthlayer-generate/commit/9b894ba0b94675eb42f72c4abb34bdc52557e5b9))
* require nthlayer-common 5.12.1 and re-pin goldens (opensrm-wo62.4.25) ([b91369b](https://github.com/rsionnach/nthlayer-generate/commit/b91369b8c067641ff28e817c1be5748f33208357))
* require nthlayer-common 5.12.1 and re-pin goldens (opensrm-wo62.4.25) ([8617a71](https://github.com/rsionnach/nthlayer-generate/commit/8617a71402b71860b174dd4a7dec55cec48f5649))
* require nthlayer-common 5.12.1 and re-pin goldens (opensrm-wo62.4.25) ([c676840](https://github.com/rsionnach/nthlayer-generate/commit/c676840166fe9ee5ef8a99e50945062eafd53fe9))
* require nthlayer-common 5.12.1 and re-pin goldens (opensrm-wo62.4.25) ([9dff70e](https://github.com/rsionnach/nthlayer-generate/commit/9dff70eb0404bcafeeda98fd18531078a4db2681))
* require nthlayer-common 5.12.1 and re-pin goldens (opensrm-wo62.4.25) ([df3a891](https://github.com/rsionnach/nthlayer-generate/commit/df3a89144c40f1b35a590341b96d0e7eabf46955))
* require nthlayer-common 5.12.2 (opensrm-jmht) ([8eac232](https://github.com/rsionnach/nthlayer-generate/commit/8eac232dee2dd55f413a9a688d2fa79f397750fe))
* require nthlayer-common 5.12.4 (opensrm-u8oo) ([5f04277](https://github.com/rsionnach/nthlayer-generate/commit/5f042776db546ec74628f0625524238d54e87638))
* say why a dashboard dependency is skipped (opensrm-ip9r) ([4928115](https://github.com/rsionnach/nthlayer-generate/commit/49281156b12a38185c2c531605e1e5c2759bdd96))
* skip event names the key to set and an example (opensrm-sjgi) ([a2966d6](https://github.com/rsionnach/nthlayer-generate/commit/a2966d63e8d854a96b4c54ab7770f5600fc99514))
* skip SLOs with no rule family everywhere (opensrm-onc6) ([e507234](https://github.com/rsionnach/nthlayer-generate/commit/e507234f3df4fd042981b3eb44ddd2286a32e8a4))
* skip untemplated database in dashboard (opensrm-wo62.4.16) ([4a8207d](https://github.com/rsionnach/nthlayer-generate/commit/4a8207de44ab40934f5d728bd61009b5019ebc0c))
* template loader rejects non-string fields (opensrm-dpf8) ([e4af216](https://github.com/rsionnach/nthlayer-generate/commit/e4af2166a31630274d247e2b221c5fb248cc4b1b))
* throughput compliance is 1, 0 or absent (opensrm-r0bx) ([ea84017](https://github.com/rsionnach/nthlayer-generate/commit/ea8401742140b7583e191fc67ae5c5e185cdf71b))
* validate-slo checks ratio-shaped SLO queries (opensrm-tuwx) ([6153f00](https://github.com/rsionnach/nthlayer-generate/commit/6153f00f6dd5f104b1fa507e73b67afc3885b134))


### Code Refactoring

* remove ServiceTypeTemplate.slo_formulas, which nothing read (opensrm-r0bx) ([ff2f865](https://github.com/rsionnach/nthlayer-generate/commit/ff2f865657bca4cdcf81b0da9d4c01f73ce0808c))


### Documentation

* claim beads with bd update --claim ([8ae54ee](https://github.com/rsionnach/nthlayer-generate/commit/8ae54eed161fc26724201f92db6c5c5711cb99d6))
* migrate writes a bound from the indicators list (opensrm-wo62.4.25) ([99d55a4](https://github.com/rsionnach/nthlayer-generate/commit/99d55a44c4063943ac7c2146faffe1b656c4a0c2))
* migrate writes a bound from the indicators list (opensrm-wo62.4.25) ([9b894ba](https://github.com/rsionnach/nthlayer-generate/commit/9b894ba0b94675eb42f72c4abb34bdc52557e5b9))
* migrate writes a bound from the indicators list (opensrm-wo62.4.25) ([b91369b](https://github.com/rsionnach/nthlayer-generate/commit/b91369b8c067641ff28e817c1be5748f33208357))
* migrate writes a bound from the indicators list (opensrm-wo62.4.25) ([8617a71](https://github.com/rsionnach/nthlayer-generate/commit/8617a71402b71860b174dd4a7dec55cec48f5649))
* migrate writes a bound from the indicators list (opensrm-wo62.4.25) ([c676840](https://github.com/rsionnach/nthlayer-generate/commit/c676840166fe9ee5ef8a99e50945062eafd53fe9))
* migrate writes a bound from the indicators list (opensrm-wo62.4.25) ([9dff70e](https://github.com/rsionnach/nthlayer-generate/commit/9dff70eb0404bcafeeda98fd18531078a4db2681))
* migrate writes a bound from the indicators list (opensrm-wo62.4.25) ([df3a891](https://github.com/rsionnach/nthlayer-generate/commit/df3a89144c40f1b35a590341b96d0e7eabf46955))
* README notes how migrate writes latency SLOs (opensrm-wo62.4.9) ([b30357d](https://github.com/rsionnach/nthlayer-generate/commit/b30357d2836c881b6f5bd46b788ad8477feefc55))
* record the cli mkdir guard among the enforced rules (opensrm-mnzi) ([d790d04](https://github.com/rsionnach/nthlayer-generate/commit/d790d04a698d62ec74f2b4bf70d89ae0d7e2c592))
* record the encoding rule and its test (opensrm-may6) ([379c1eb](https://github.com/rsionnach/nthlayer-generate/commit/379c1eb63d807980de509a8dea6fe27052c42485))
* say that configs saved by earlier versions load again (opensrm-p520) ([da65d11](https://github.com/rsionnach/nthlayer-generate/commit/da65d1112a221c37a7fa8d63d5303bee1de00687))
* say what config set and setup keep and now refuse (opensrm-bkgi) ([8cf1933](https://github.com/rsionnach/nthlayer-generate/commit/8cf193326d4faf4aba4295b7e4c4995532d4c71c))
* upgrade note for absent ratios and SLONotEvaluable (opensrm-r0bx) ([b366d2e](https://github.com/rsionnach/nthlayer-generate/commit/b366d2e031c4c86b98d77c52aeb36b81e30e2bd5))
* validate --strict can now fail on a broken registry file (opensrm-ohs1) ([7419840](https://github.com/rsionnach/nthlayer-generate/commit/7419840f087161e94c1dd9469e8c51fb3e6c3c21))
* validate-slo advisory notes from the tuwx gate (opensrm-tuwx) ([1b79998](https://github.com/rsionnach/nthlayer-generate/commit/1b79998e1ecb0dfc1857d25c5696eee7cda990e7))

## [4.1.0](https://github.com/rsionnach/nthlayer-generate/compare/v4.0.11...v4.1.0) (2026-11-07)


### Features

* **recording-rules:** an error budget for every request-ratio SLO (opensrm-zo0o) ([f975bb5](https://github.com/rsionnach/nthlayer-generate/commit/f975bb5275905f551eb9c26becf30cf1fde092f7))


### Bug Fixes

* require nthlayer-common 5.12.0 ([7465f68](https://github.com/rsionnach/nthlayer-generate/commit/7465f688d7c7d3dcbd0498606d5862a6f2fde8de))


### Documentation

* upgrade note and doc drift for per-SLO error budgets (opensrm-zo0o) ([8166326](https://github.com/rsionnach/nthlayer-generate/commit/81663268dba807fb564427ef4368038de7d71084))

## [4.0.11](https://github.com/rsionnach/nthlayer-generate/compare/v4.0.10...v4.0.11) (2026-11-02)


### Bug Fixes

* require nthlayer-common 5.11.0 ([23cf2cd](https://github.com/rsionnach/nthlayer-generate/commit/23cf2cd7267484828b2ae4cdd5601cbba73a4689))
* require nthlayer-common 5.11.0 ([9e32dd8](https://github.com/rsionnach/nthlayer-generate/commit/9e32dd8cb70ef69e639fffdb4cc00fcd4ce0a3b1))

## [4.0.10](https://github.com/rsionnach/nthlayer-generate/compare/v4.0.9...v4.0.10) (2026-11-02)


### Bug Fixes

* require nthlayer-common 5.10.1 (opensrm-e9ts goldens) ([2b62749](https://github.com/rsionnach/nthlayer-generate/commit/2b62749e6bf52139f8a3e1cd37f75f2f05d52f3c))
* require nthlayer-common 5.10.1; legacy lag/freshness SLOs lose their error budget (opensrm-e9ts) ([97d6a9a](https://github.com/rsionnach/nthlayer-generate/commit/97d6a9a836f60baf4344e919971918b94a2d899e))

## [4.0.9](https://github.com/rsionnach/nthlayer-generate/compare/v4.0.8...v4.0.9) (2026-11-02)


### Bug Fixes

* **recording-rules:** take the error-budget series from the shared contract (opensrm-h0at) ([de9773a](https://github.com/rsionnach/nthlayer-generate/commit/de9773aa7e9f68edfb4df35faa68c45178b60071))
* **recording-rules:** take the error-budget series from the shared contract (opensrm-h0at) ([aba8a4b](https://github.com/rsionnach/nthlayer-generate/commit/aba8a4bf8afa406f85972dd4f39eacf5dc813c4c))
* require nthlayer-common 5.10.0 ([b62e252](https://github.com/rsionnach/nthlayer-generate/commit/b62e2521b1c65ca1ed2c0e1ef748098981c52732))
* require nthlayer-common 5.10.0 ([5601579](https://github.com/rsionnach/nthlayer-generate/commit/56015790b2be7a4344f7a04c215708ac81c40c66))

## [4.0.8](https://github.com/rsionnach/nthlayer-generate/compare/v4.0.7...v4.0.8) (2026-11-01)


### Bug Fixes

* require nthlayer-common 5.9.1 ([6728cda](https://github.com/rsionnach/nthlayer-generate/commit/6728cda230c0c193fb9b287df9269c3a9aae1c1b))
* require nthlayer-common 5.9.1 ([4426446](https://github.com/rsionnach/nthlayer-generate/commit/4426446d5bc2820c0d5642866c273213b68dda05))

## [4.0.7](https://github.com/rsionnach/nthlayer-generate/compare/v4.0.6...v4.0.7) (2026-11-01)


### Bug Fixes

* require nthlayer-common 5.9.0 ([1a5a240](https://github.com/rsionnach/nthlayer-generate/commit/1a5a2404e2c50ac1cc4ad1367cb5b3e7cd7c7a63))
* require nthlayer-common 5.9.0 ([0741b4b](https://github.com/rsionnach/nthlayer-generate/commit/0741b4b1a75711b7e3bace8976b9ada5df9c28cd))

## [4.0.6](https://github.com/rsionnach/nthlayer-generate/compare/v4.0.5...v4.0.6) (2026-10-31)


### Bug Fixes

* Docker image and contributor docs state Apache-2.0, not MIT (opensrm-bqfj) ([a4133db](https://github.com/rsionnach/nthlayer-generate/commit/a4133db6631b3ac6cd29248b052d8c91bdbfeff0))
* Docker image and contributor docs state Apache-2.0, not MIT (opensrm-bqfj) ([28466f1](https://github.com/rsionnach/nthlayer-generate/commit/28466f15443904cc21505b3226d1becd18d67e7b))
* require nthlayer-common 5.8.1 ([a000a74](https://github.com/rsionnach/nthlayer-generate/commit/a000a74c2d210cef61161298a3939b83e773320e))
* require nthlayer-common 5.8.1 ([c0a93ae](https://github.com/rsionnach/nthlayer-generate/commit/c0a93ae80e9f5932d013b1a6de3489db4b1f2ff1))

## [4.0.5](https://github.com/rsionnach/nthlayer-generate/compare/v4.0.4...v4.0.5) (2026-10-31)


### Bug Fixes

* ship the Apache-2.0 LICENSE and declare it in package metadata (opensrm-bqfj) ([36e7dfc](https://github.com/rsionnach/nthlayer-generate/commit/36e7dfccf5d312f57ce6baacbd172434b1d947b5))
* ship the Apache-2.0 LICENSE and declare it in package metadata (opensrm-bqfj) ([b9e78ef](https://github.com/rsionnach/nthlayer-generate/commit/b9e78ef72d9ba6836ceabb01ab9f2a93e35f8dcd))

## [4.0.4](https://github.com/rsionnach/nthlayer-generate/compare/v4.0.3...v4.0.4) (2026-10-31)


### Bug Fixes

* apply --dry-run honours --output json (opensrm-wlt1) ([222aa0a](https://github.com/rsionnach/nthlayer-generate/commit/222aa0a751afd948158b411bec9690f0850652be))
* apply --dry-run honours --output json (opensrm-wlt1) ([b471afd](https://github.com/rsionnach/nthlayer-generate/commit/b471afd56c7ce80b9fc28b37e3a2c702072e05a3))

## [4.0.3](https://github.com/rsionnach/nthlayer-generate/compare/v4.0.2...v4.0.3) (2026-10-31)


### Bug Fixes

* keep apply -v progress off stdout in JSON mode (opensrm-f751) ([5f1ee1e](https://github.com/rsionnach/nthlayer-generate/commit/5f1ee1e482dce7d11b8da82556a1d0452c8fe0e0))
* keep apply -v progress off stdout in JSON mode (opensrm-f751) ([f973c0a](https://github.com/rsionnach/nthlayer-generate/commit/f973c0ac1199223bc475ff1088d8fb3ff47f8de1))


### Documentation

* apply --output json keeps progress and warnings off stdout (opensrm-f751) ([471b2a7](https://github.com/rsionnach/nthlayer-generate/commit/471b2a7298a1ccfc17b82138dd69839131abb712))

## [4.0.2](https://github.com/rsionnach/nthlayer-generate/compare/v4.0.1...v4.0.2) (2026-10-31)


### Bug Fixes

* send CLI logs to stderr so plan/apply JSON stdout parses (opensrm-iiay) ([2bb26b9](https://github.com/rsionnach/nthlayer-generate/commit/2bb26b9bd593c33fd5741e47b18b250db5b97a40))
* send CLI logs to stderr so plan/apply JSON stdout parses (opensrm-iiay) ([d76609d](https://github.com/rsionnach/nthlayer-generate/commit/d76609d3c76cedaba11c071649c82d82aa96c1c5))


### Documentation

* CLI warnings now print to stderr, DEBUG/INFO hidden unless -v (opensrm-iiay) ([aacc6f2](https://github.com/rsionnach/nthlayer-generate/commit/aacc6f291278dc5806f7d1df136cfe154cb10fee))

## [4.0.1](https://github.com/rsionnach/nthlayer-generate/compare/v4.0.0...v4.0.1) (2026-10-30)


### Bug Fixes

* one set of dashboard panels per dependency technology (opensrm-wo62.4.22) ([66841e9](https://github.com/rsionnach/nthlayer-generate/commit/66841e9a7dc52b25a9f8fbb04f921eeb4ea41ef3))
* port legacy assertions onto the manifest path; dedupe dashboard technology panels (opensrm-wo62.4.22) ([35edcd7](https://github.com/rsionnach/nthlayer-generate/commit/35edcd7c4e0fc3cf7cb8446fd00de0f906b24ea3))


### Documentation

* dashboard technology panels appear once per technology (opensrm-wo62.4.22) ([0c47795](https://github.com/rsionnach/nthlayer-generate/commit/0c47795a60a715baa5b8c62ae7b5e74cd0580fef))

## [4.0.0](https://github.com/rsionnach/nthlayer-generate/compare/v3.5.0...v4.0.0) (2026-10-30)


### ⚠ BREAKING CHANGES

* nthlayer_generate.specs no longer exports parse_service_file, ServiceContext or Resource, and the modules specs.parser, specs.environments, specs.environment_merger, specs.variable_substitution and specs.template are removed. Load any manifest format with nthlayer_common.manifest.load_manifest(path, environment=...). The ServiceContext/Resource dataclasses remain internal in specs.models (opensrm-wo62.4.20).
* removed nthlayer_generate.generators.generate_sloth_spec, nthlayer_generate.recording_rules.build_recording_rules (and the recording_rules.builder module), nthlayer_generate.orchestrator.ResourceDetector, generators.sloth.convert_to_sloth_slo, generators.alerts.generate_alerts_for_service / extract_dependencies, specs.helpers.infer_technology_from_name / TECH_KEYWORDS, loki.generator.generate_loki_alerts_for_service_file / extract_dependencies_from_resources, dashboards.builder_sdk.build_dashboard, dashboards.sdk_adapter.create_service_dashboard and dashboards.validator.extract_technologies / extract_custom_overrides. Use the *_from_manifest functions with nthlayer_common.manifest.load_manifest.
* nthlayer_generate.cli no longer exports validate_dashboard_command or list_intents_command, and the modules nthlayer_generate.cli.dashboard_validate, nthlayer_generate.cli.dependencies and nthlayer_generate.slos.dependencies are removed.

### Code Refactoring

* delete the legacy parse_service_file loader (opensrm-wo62.4.6) ([bae7693](https://github.com/rsionnach/nthlayer-generate/commit/bae7693045ff914ee57aa56efb74f3fb49882ea5))
* delete the legacy ServiceContext/Resource generator entry points (opensrm-wo62.4.6) ([ea3db85](https://github.com/rsionnach/nthlayer-generate/commit/ea3db853d8f266384a8b23225346675db9f741e0))
* delete the unwired dependencies and dashboard-validate commands (opensrm-wo62.4.6) ([b50469b](https://github.com/rsionnach/nthlayer-generate/commit/b50469b29e58aae9d4979db6e83da17ef6659cbe))


### Documentation

* 4.0.0 upgrade note and docs for the removed legacy stack (opensrm-wo62.4.6) ([f733dd3](https://github.com/rsionnach/nthlayer-generate/commit/f733dd30a05c6ec093a1938c1de75f144c7aa689))

## [3.5.0](https://github.com/rsionnach/nthlayer-generate/compare/v3.4.0...v3.5.0) (2026-10-29)


### Features

* validate loads legacy files through nthlayer-common (opensrm-wo62.4.19) ([62f52ec](https://github.com/rsionnach/nthlayer-generate/commit/62f52ecc65e688a5fbbb951d72e60b3873510176))
* validate loads legacy files through nthlayer-common (opensrm-wo62.4.19) ([480e519](https://github.com/rsionnach/nthlayer-generate/commit/480e5198d735f777786bcccf494e31b7114fe81e))

## [3.4.0](https://github.com/rsionnach/nthlayer-generate/compare/v3.3.0...v3.4.0) (2026-10-29)


### Features

* plan/apply detect from the ReliabilityManifest and use the manifest handlers (opensrm-wo62.4.5) ([895dd98](https://github.com/rsionnach/nthlayer-generate/commit/895dd98e2b9491165bab0e18f5256343fbcffc9b))
* plan/apply detect from the ReliabilityManifest and use the manifest handlers (opensrm-wo62.4.5) ([9d503f6](https://github.com/rsionnach/nthlayer-generate/commit/9d503f6fd78e1837111b2c09922b84d28ef0603b))


### Bug Fixes

* require nthlayer-common 5.8.0 (opensrm-wo62.4.5) ([79b6c07](https://github.com/rsionnach/nthlayer-generate/commit/79b6c07aeaaaa0be161b1553656f3af772765497))

## [3.3.0](https://github.com/rsionnach/nthlayer-generate/compare/v3.2.0...v3.3.0) (2026-10-29)


### Features

* move slo, validate-slo, ownership, setup-pagerduty, diff-envs onto nthlayer-common (opensrm-wo62.4.4) ([7e64f87](https://github.com/rsionnach/nthlayer-generate/commit/7e64f87295ff215e5388ea9970e16cbc4e81a364))


### Bug Fixes

* diff-envs classifies manifest fields by declared type (opensrm-wo62.4.4) ([de8dd2c](https://github.com/rsionnach/nthlayer-generate/commit/de8dd2c46d26efe405989af4811b57a9cfe66f3f))


### Code Refactoring

* move slo, validate-slo, ownership, setup-pagerduty, diff-envs onto nthlayer-common (opensrm-wo62.4.4) ([d47d796](https://github.com/rsionnach/nthlayer-generate/commit/d47d796a95c6e14a6355e2ab0808c33afa45f11b))

## [3.2.0](https://github.com/rsionnach/nthlayer-generate/compare/v3.1.1...v3.2.0) (2026-10-28)


### Features

* move *_from_manifest commands onto nthlayer-common (opensrm-wo62.4.3) ([98e1029](https://github.com/rsionnach/nthlayer-generate/commit/98e1029a77a4d5c56d5217d285716850c67246ee))
* read common 5.7.0's latency threshold and declared dependency technology (opensrm-wo62.4.3) ([a30232d](https://github.com/rsionnach/nthlayer-generate/commit/a30232ddae21718308a0b6dd3084d9e644232b1f))


### Bug Fixes

* deterministic dependency order; generate-slo reports model errors (opensrm-wo62.4.3) ([67dde7b](https://github.com/rsionnach/nthlayer-generate/commit/67dde7b3700a173af15b3a170842383b4f1a5234))


### Code Refactoring

* move *_from_manifest commands onto nthlayer-common (opensrm-wo62.4.3) ([b8f49b4](https://github.com/rsionnach/nthlayer-generate/commit/b8f49b4a1a61de3f436c7730cebc72fc9421cef2))

## [3.1.1](https://github.com/rsionnach/nthlayer-generate/compare/v3.1.0...v3.1.1) (2026-10-27)


### Bug Fixes

* require nthlayer-common 5.6.0; re-pin template-user goldens (opensrm-wo62.4.1) ([c47b808](https://github.com/rsionnach/nthlayer-generate/commit/c47b808d63b3bae3d3c3979abd80a316fcb4f0d7))
* require nthlayer-common 5.6.0; re-pin template-user goldens (opensrm-wo62.4.1) ([c0aaabc](https://github.com/rsionnach/nthlayer-generate/commit/c0aaabc6bbb5072f1e86724704e072b87761328a))

## [3.1.0](https://github.com/rsionnach/nthlayer-generate/compare/v3.0.0...v3.1.0) (2026-10-27)


### Features

* "Judgment thresholds" section in ai-gate api docs (opensrm-wo62.2) ([7f376b1](https://github.com/rsionnach/nthlayer-generate/commit/7f376b1bb210acadbdefd8e95c98a7b8ca5ac860))
* breach and not-evaluable alerts on judgment-threshold bounds (opensrm-wo62.2) ([35c7727](https://github.com/rsionnach/nthlayer-generate/commit/35c77279fc4f8a33fdb4e4d1d99760ccf5c58976))
* Brier and 30-day feedback-latency threshold recording rules (opensrm-wo62.2) ([e60c8e8](https://github.com/rsionnach/nthlayer-generate/commit/e60c8e89e74b69497d0a80dfe4c35497657bde49))
* judgment-threshold recording rules, alerts and docs (opensrm-wo62.2) ([3ecd05b](https://github.com/rsionnach/nthlayer-generate/commit/3ecd05b8ada6fb5ca2ba38b6a38fd87fd43d0520))

## [3.0.0](https://github.com/rsionnach/nthlayer-generate/compare/v2.1.2...v3.0.0) (2026-10-27)


### ⚠ BREAKING CHANGES

* nthlayer_generate.specs no longer exports load_manifest, ReliabilityManifest, SLODefinition or ManifestLoadError, and the modules specs.manifest, specs.loader and specs.opensrm_parser are removed. Import them from nthlayer_common.manifest. Every *_from_manifest function takes nthlayer_common's ReliabilityManifest. ContractRegistry.get_contract is replaced by get_contracts / promised_availability. srm/v1 SLOs declare PromQL under indicator.query; a top-level query is not read (opensrm-0i5h).

### Features

* **cli:** docs/backstage dry-run report common's ManifestLoadError (opensrm-wo62.1) ([1c84dc8](https://github.com/rsionnach/nthlayer-generate/commit/1c84dc897576daa773479efc9a4a0edbeb164850))
* consume nthlayer-common's manifest model; retire generate's own (opensrm-wo62.1) ([a705e5a](https://github.com/rsionnach/nthlayer-generate/commit/a705e5a9a5aa55f046db969311a4a9627a1507ff))
* **contracts:** compare v2 dependency expectations as ratios (opensrm-wo62.1) ([037b389](https://github.com/rsionnach/nthlayer-generate/commit/037b3894c585b538d396c07b3bc0af3f93ba59ab))
* **recording-rules:** judgment threshold rules from common's JudgmentThreshold (opensrm-wo62.1) ([3ff55c8](https://github.com/rsionnach/nthlayer-generate/commit/3ff55c8e16fe1524f8e5b70d0a648ae9f938017e))
* **specs:** generate-owned helpers over common's manifest model (opensrm-wo62.1) ([418050b](https://github.com/rsionnach/nthlayer-generate/commit/418050bed4ba72a57ae8bd9fa758c80c68d2ce81))


### Bug Fixes

* **migrate:** carry judgment thresholds into the migrated srm/v1 file (opensrm-wo62.1) ([db99e3c](https://github.com/rsionnach/nthlayer-generate/commit/db99e3c4d38b189217b04306453a916e28fbb09c))
* **migrate:** feedback_latency thresholds round-trip exactly; report srm/v1-incompatible SLOs (opensrm-wo62.1) ([21bdbea](https://github.com/rsionnach/nthlayer-generate/commit/21bdbead354b0c5ffe3a9e7715d46b9a5f8cc27e))
* **migrate:** no SLO type for judgment thresholds in migrated ai-gates (opensrm-wo62.1) ([c4c2d68](https://github.com/rsionnach/nthlayer-generate/commit/c4c2d68af540a45a760fba7b1b91baaae48e625f))
* **migrate:** write the SLO type so common loads migrated manifests (opensrm-wo62.1) ([e074fc0](https://github.com/rsionnach/nthlayer-generate/commit/e074fc01e3a34bcc5521acd438340afed3c06675))
* **sloth:** no malformed PromQL for latency SLOs without a query (opensrm-wo62.1) ([4d1ef8c](https://github.com/rsionnach/nthlayer-generate/commit/4d1ef8c28b8617f4b213e50f5950f80ebb8b203f))
* **validate:** narrow the TypeError catch to contract checks (opensrm-wo62.1) ([ee48f7d](https://github.com/rsionnach/nthlayer-generate/commit/ee48f7d968df85284b735e0f3651f94580e5f7f8))


### Dependencies

* require nthlayer-common 5.5.0 (opensrm-wo62.1) ([03071ba](https://github.com/rsionnach/nthlayer-generate/commit/03071ba2df1395c1d0e4a4c844f8432aaf185065))


### Documentation

* complete the 3.0.0 upgrade notes; golden update flag truthiness (opensrm-wo62.1) ([a946c88](https://github.com/rsionnach/nthlayer-generate/commit/a946c88c72ca33f61e6edb6bf908cb2ec1ed441a))
* generate reads manifests through nthlayer-common (opensrm-wo62.1) ([bb5a02f](https://github.com/rsionnach/nthlayer-generate/commit/bb5a02fbe3e3512de34c2ec2057894f2ca5046b2))

## [2.1.2](https://github.com/rsionnach/nthlayer-generate/compare/v2.1.1...v2.1.2) (2026-10-24)


### Dependencies

* require nthlayer-common 5.4.0 (opensrm-wo62.1) ([6b3b64d](https://github.com/rsionnach/nthlayer-generate/commit/6b3b64d699180d4476a039e19226867e4de3e5ef))


### Documentation

* document workers observe verify/portfolio/scorecard/check-deploy (opensrm-3ntg) ([4330fab](https://github.com/rsionnach/nthlayer-generate/commit/4330fabce5f1a17c47b3498f23b9c1180f994642))
* drop seven nonexistent commands and eleven undefined flags (opensrm-3ntg) ([c0d3872](https://github.com/rsionnach/nthlayer-generate/commit/c0d3872b916a4dfa64f008019c58148a53da6b5f))

## [2.1.1](https://github.com/rsionnach/nthlayer-generate/compare/v2.1.0...v2.1.1) (2026-10-23)


### Dependencies

* require nthlayer-common 5.3.1 (opensrm-dww5) ([6468d90](https://github.com/rsionnach/nthlayer-generate/commit/6468d9078e6e8ccd6f3fb9fed2c5920057c1a22a))

## [2.1.0](https://github.com/rsionnach/nthlayer-generate/compare/v2.0.7...v2.1.0) (2026-10-23)


### Features

* **cli:** migrate-manifest converts opensrm/v1 manifests (opensrm-pnmv) ([7991214](https://github.com/rsionnach/nthlayer-generate/commit/7991214d54dc948c44eac6995222431d6630de42))


### Dependencies

* require nthlayer-common 5.3.0 (opensrm-pnmv) ([0be7ab9](https://github.com/rsionnach/nthlayer-generate/commit/0be7ab9f664ed22bfd2f12402d98623cc734d081))

## [2.0.7](https://github.com/rsionnach/nthlayer-generate/compare/v2.0.6...v2.0.7) (2026-10-21)


### Dependencies

* require nthlayer-common 5.2.0 (opensrm-g35i) ([4b38cef](https://github.com/rsionnach/nthlayer-generate/commit/4b38cef24fbfacc26488d67962326dafe60891b9))

## [2.0.6](https://github.com/rsionnach/nthlayer-generate/compare/v2.0.5...v2.0.6) (2026-10-12)


### Dependencies

* require nthlayer-common 5.0.0 (opensrm-7zpz) ([27240e3](https://github.com/rsionnach/nthlayer-generate/commit/27240e3677d3bcb378b8422b7d7b6bc0dbd1cf56))

## [2.0.5](https://github.com/rsionnach/nthlayer-generate/compare/v2.0.4...v2.0.5) (2026-10-11)


### Bug Fixes

* **migrate:** migrate ai-gate srm/v1 judgment magnitudes to judgment_threshold (opensrm-tnz3) ([571087a](https://github.com/rsionnach/nthlayer-generate/commit/571087a2a70c50c667fc3fbeb6d0e620d1fcf560))


### Dependencies

* require nthlayer-common 4.0.0 (opensrm-tnz3) ([a520e4a](https://github.com/rsionnach/nthlayer-generate/commit/a520e4a9b7155f3aed367ae86d4820872186c950))

## [2.0.4](https://github.com/rsionnach/nthlayer-generate/compare/v2.0.3...v2.0.4) (2026-10-09)

### ⚠️ Behaviour changes in `nthlayer setup`

* **It now exits 1 when it fails.** Previously every failure printed an error
  and exited 0, so a CI step invoking `nthlayer setup` passed regardless. Any
  pipeline that relied on that will start failing — which is the point, but it
  will be a new failure.
* **It now writes `tier: critical|standard|low` instead of `tier: 1|2|3`.** The
  integer form was never accepted by `nthlayer validate`, so no valid manifest
  changes meaning; but a manifest generated by the wizard at 2.0.3 or earlier
  needs its `tier` field rewritten to the name. A deliberate skip (declining to
  create a service, or declining an overwrite) still exits 0.


### Bug Fixes

* **setup:** label the manifest encode handler as defensive and unreached (opensrm-h9fq) ([f08a9bd](https://github.com/rsionnach/nthlayer-generate/commit/f08a9bd597daf0ed95fa74d66e386ea86c4fa27c))
* **setup:** a failed write no longer truncates an existing manifest or removes a symlink (opensrm-h9fq) ([07a3ccf](https://github.com/rsionnach/nthlayer-generate/commit/07a3ccf6c88e11fc0ffb0cb401f8d737e4a540ab))
* **setup:** exit non-zero when the wizard fails (opensrm-h9fq) ([24c55de](https://github.com/rsionnach/nthlayer-generate/commit/24c55ded52a61769b5e378727c7f0974319ac8ba))
* **setup:** harden the write, mkdir and target check (opensrm-h9fq) ([81bf295](https://github.com/rsionnach/nthlayer-generate/commit/81bf2959ecff8198b024a685c8929a33a5143188))
* **setup:** quote the service name, which YAML retyped (opensrm-h9fq) ([00bb28f](https://github.com/rsionnach/nthlayer-generate/commit/00bb28fb636d9e9733617fcd228ca431dc8995a4))
* **setup:** stop the wizard writing a manifest validate rejects (opensrm-h9fq) ([8b3894e](https://github.com/rsionnach/nthlayer-generate/commit/8b3894e19aedef9938a4f28b74313dcaafc8d1a0))
* **setup:** a failed write no longer deletes an existing manifest (opensrm-h9fq) ([a1e5f6c](https://github.com/rsionnach/nthlayer-generate/commit/a1e5f6c2132f5afc702564312cc54d01df19d672))


### Documentation

* **setup:** correct the service-name rule's documentation (opensrm-h9fq) ([f5fc539](https://github.com/rsionnach/nthlayer-generate/commit/f5fc539973043b93f168a40c8b188fc029bcee16))
* **setup:** tidy stale comments around the shared name-rule table (opensrm-h9fq) ([cbb7776](https://github.com/rsionnach/nthlayer-generate/commit/cbb7776d243d8a1f79d7c55e93a284c2f8127a8e))
* **setup:** finish correcting the service-name rule's documentation (opensrm-h9fq) ([7956a1b](https://github.com/rsionnach/nthlayer-generate/commit/7956a1b9d97e08e212bba3855df2f2365cd2caa9))

## [2.0.3](https://github.com/rsionnach/nthlayer-generate/compare/v2.0.2...v2.0.3) (2026-10-09)


### Bug Fixes

* **init:** name only the characters the team guard actually rejects (opensrm-t4rd) ([da46bd4](https://github.com/rsionnach/nthlayer-generate/commit/da46bd4135eae6f527c4d9a96c81f27770539149))
* **init:** quote team values that YAML would retype (opensrm-t4rd) ([b8a2570](https://github.com/rsionnach/nthlayer-generate/commit/b8a2570acdd0053ccbd81467e3c13d39108835ce))
* **init:** quote the service name, which YAML retyped for no/yes/null (opensrm-t4rd) ([aa7cce7](https://github.com/rsionnach/nthlayer-generate/commit/aa7cce7e8da0ca8e1cee7c2e7c6ef748b49a6563))
* **init:** report a blank team as required, not as a control character (opensrm-t4rd) ([45dc02b](https://github.com/rsionnach/nthlayer-generate/commit/45dc02bed2fd4f063d4b58849aa2f0379703f1d0))
* **init:** stop corrupting non-BMP team names and crashing on 0b_ (opensrm-t4rd) ([062bb38](https://github.com/rsionnach/nthlayer-generate/commit/062bb3808559653023ce5da497beeca3412865cb))
* **init:** stop exiting 0 after writing a manifest that is wrong ([29ede75](https://github.com/rsionnach/nthlayer-generate/commit/29ede754445cc9bcf2a36e2509881ba56605d907))
* **init:** write manifests as UTF-8 and roll back a failed write (opensrm-t4rd) ([2b0f401](https://github.com/rsionnach/nthlayer-generate/commit/2b0f401908f062006f5f4a75b7fc11c0f0e9891f))


### Documentation

* **init:** correct stale cross-file claims around the scalar helpers (opensrm-t4rd) ([fb4c8a2](https://github.com/rsionnach/nthlayer-generate/commit/fb4c8a246e7d92b9e5f6dadae57d39fffd36840b))
* **init:** make the citation guard honest about its own reach (opensrm-t4rd) ([f40b0d8](https://github.com/rsionnach/nthlayer-generate/commit/f40b0d846528f39570e7ec2f9e7045d67a8591b4))

## [2.0.2](https://github.com/rsionnach/nthlayer-generate/compare/v2.0.1...v2.0.2) (2026-10-06)


### Documentation

* **deps:** section the comment so live policy is not filed as history ([bf3bfa6](https://github.com/rsionnach/nthlayer-generate/commit/bf3bfa680c20475890d5d17f75489356e457c020))
* **deps:** stop the floor rationale asserting a floor that moved ([1fd53fa](https://github.com/rsionnach/nthlayer-generate/commit/1fd53fae50cb5ff88c3bbfa3fa7971c763908c5a))

## [2.0.1](https://github.com/rsionnach/nthlayer-generate/compare/v2.0.0...v2.0.1) (2026-09-28)


### Bug Fixes

* bound the nthlayer-common range to the versions actually tested ([d749cce](https://github.com/rsionnach/nthlayer-generate/commit/d749cce37e0b31e85df18764bc944e91e4a7c164))
* bound the nthlayer-common range to the versions actually tested (opensrm-z7gn) ([461e887](https://github.com/rsionnach/nthlayer-generate/commit/461e887a2d7c03f229a587c664d72403d6eca175))
* close R5 correctness minors on the init doc guard (opensrm-noc6) ([c9748b4](https://github.com/rsionnach/nthlayer-generate/commit/c9748b42a37f8552493714ada63f9dfd449f6701))
* correct init doc drift and non-interactive UX (opensrm-noc6) ([9977697](https://github.com/rsionnach/nthlayer-generate/commit/99776970f25d64f0da4a54d3e0c41ab228e28c90))
* extend init doc/parser guard to reference/cli.md (opensrm-noc6) ([22f25de](https://github.com/rsionnach/nthlayer-generate/commit/22f25decb594d55b1fa1539f5c325fa30debe8c1))
* make the init menu the manifest service-type vocabulary (opensrm-8qpd) ([85efd2e](https://github.com/rsionnach/nthlayer-generate/commit/85efd2e39fbff05b2dffd210b37c065c34ca89f6))
* make the init menu the manifest service-type vocabulary (opensrm-8qpd) ([a8bfafd](https://github.com/rsionnach/nthlayer-generate/commit/a8bfafd92d5f46f3367c583cd2ef716a054917b0))
* wire --no-interactive on init and correct its docs (opensrm-noc6) ([e442cd8](https://github.com/rsionnach/nthlayer-generate/commit/e442cd8f0c649e424bd35a794da2d4406065ecb5))
* wire --no-interactive on init and correct its docs page (opensrm-noc6) ([6855d83](https://github.com/rsionnach/nthlayer-generate/commit/6855d83e450e35caae7a23661845cdfc18179c92))


### Documentation

* **tests:** state which half of rule 10 the container guard enforces ([4d54f95](https://github.com/rsionnach/nthlayer-generate/commit/4d54f95d77a373e40802fdec95fdb85fff407f8f))

## [2.0.0](https://github.com/rsionnach/nthlayer-generate/compare/v1.1.1...v2.0.0) (2026-08-27)


### ⚠ BREAKING CHANGES

* the `web` service type is now the OpenSRM extension type `x-web`. Existing manifests keep working — `web` resolves as an alias — but generated output changes: Backstage entity JSON, the plugin's ServiceContext['type'] union, the `type` label on Sloth rules, and manifests rewritten by `nthlayer migrate` all now carry `x-web`. Downstream consumers keying on `type="web"` must be updated; they will stop matching rather than error. `${type}` substitution deliberately keeps the authored spelling, since it targets pre-existing metrics. Requires nthlayer-common>=2.0.0.

### Features

* rename the web service type to the spec extension x-web (opensrm-z3ab) ([040bdaa](https://github.com/rsionnach/nthlayer-generate/commit/040bdaac405a1116069213a9e4622c60dc413a27))


### Bug Fixes

* carry authored_type across every construction path (opensrm-z3ab) ([2d0eda9](https://github.com/rsionnach/nthlayer-generate/commit/2d0eda9c2384b8b21350b61589cdf24401417a32))
* import service-type rule from nthlayer-common (opensrm-z3ab) ([d227a3b](https://github.com/rsionnach/nthlayer-generate/commit/d227a3bb109172bcbaa4c05dcedb7287e142cf7d))
* import service-type rule from nthlayer-common (opensrm-z3ab) ([494f9b6](https://github.com/rsionnach/nthlayer-generate/commit/494f9b6de087f28bff1d0223bc6c3a33a0c8320b))
* keep the authored spelling for ${type} substitution (opensrm-z3ab) ([8292d9c](https://github.com/rsionnach/nthlayer-generate/commit/8292d9c7f9e818bbbc3fcce227de371d566bf000))
* require nthlayer-common&gt;=2.0.0 (opensrm-z3ab) ([21ce3ab](https://github.com/rsionnach/nthlayer-generate/commit/21ce3ab65ff2c041d05f59377929c0b9d11adfc6))
* resolve service type once in init, restore template vocabulary (opensrm-z3ab) ([8352615](https://github.com/rsionnach/nthlayer-generate/commit/8352615bf2976ab988b1fb256d3ea99f503cc82c))


### Documentation

* correct the versioning policy and a stale field comment (opensrm-z3ab) ([5f8866a](https://github.com/rsionnach/nthlayer-generate/commit/5f8866a447fcd6f259de18b5afaa3af51cd377e4))
* document the real branching and release flow (opensrm-z9sz) ([698421a](https://github.com/rsionnach/nthlayer-generate/commit/698421a8f1aefae45165ebc1d345dccb6199d844))
* note where the resolved and authored spellings each belong (opensrm-z3ab) ([104ceb6](https://github.com/rsionnach/nthlayer-generate/commit/104ceb663e03c71992de9b66f66fe777ac985903))
* rewrite contributing guide (opensrm-tu04.4) ([#14](https://github.com/rsionnach/nthlayer-generate/issues/14)) ([7c8f621](https://github.com/rsionnach/nthlayer-generate/commit/7c8f6213864687c26e6f46842c29f04143f41354))
* trim fix-archaeology, fix a stale comment and a vacuous test (opensrm-z3ab) ([124e692](https://github.com/rsionnach/nthlayer-generate/commit/124e692565b5f9f516e6c72bc0280a26810c6b3c))

## [1.1.1](https://github.com/rsionnach/nthlayer-generate/compare/v1.1.0...v1.1.1) (2026-06-08)


### Bug Fixes

* **ci:** add tag-push + workflow_dispatch triggers to release.yml ([0beff7b](https://github.com/rsionnach/nthlayer-generate/commit/0beff7ba2bdae76c8208b13876d83e28907204dc))
* **ci:** move release smoke to tests/release-smoke/ (avoid collision) ([08185ac](https://github.com/rsionnach/nthlayer-generate/commit/08185acb937b1d091be956962e6a3fe67250980d))
* **lint:** autofix 23 ruff I001 import-order violations ([15c1dd2](https://github.com/rsionnach/nthlayer-generate/commit/15c1dd20f1c6c762e08ca6f8372e99eadec2cbf5))
* **tests:** set pythonpath=["src"] so pytest finds nthlayer_generate ([a6621e3](https://github.com/rsionnach/nthlayer-generate/commit/a6621e3a778245ec9461b8c66d38988a2c95e26d))


### Documentation

* **CLAUDE.md:** document release-please + smoke gate + Dependabot ([2146eb4](https://github.com/rsionnach/nthlayer-generate/commit/2146eb423018a21d31c2152fcc70595bc3fc01f4))
* link to ecosystem testing conventions (opensrm-2wkc) ([77a3411](https://github.com/rsionnach/nthlayer-generate/commit/77a341100b11882ab723768c1b35b933674bec6a))
* thin CLAUDE.md; defer to AGENTS.md + existing docs/ ([922d203](https://github.com/rsionnach/nthlayer-generate/commit/922d20397a6f8aa4727ec0e0e09021437454bff8))

## [1.1.0](https://github.com/rsionnach/nthlayer-generate/compare/v1.0.0...v1.1.0) (2026-05-10)


### Features

* **cli:** add `nthlayer migrate-manifest` for v1→v2 migration (P2-A.2) ([81fa10e](https://github.com/rsionnach/nthlayer-generate/commit/81fa10ed5e93a79f57afd13cc5068e9af62d4f18))


### Bug Fixes

* **slo:** distinguish None (no data) from 0.0 (total outage) in collect CLI ([895428e](https://github.com/rsionnach/nthlayer-generate/commit/895428ea02ae1924a3e07783ab353a2114af57c1))


### Code Refactoring

* **slo:** unconditional percentage-&gt;ratio at OpenSLO boundary ([66346b9](https://github.com/rsionnach/nthlayer-generate/commit/66346b96ec4568489cb55fc30f3981c72685a734))


### Documentation

* **CLAUDE.md:** consolidation refs + e1gk auto-memory updates ([89fb35a](https://github.com/rsionnach/nthlayer-generate/commit/89fb35af304c184a5c73410485919f2b0494aee7))
* **CLAUDE.md:** document migrate-manifest CLI ([82c230e](https://github.com/rsionnach/nthlayer-generate/commit/82c230efdedb2baee9bffc08f4b3d83c1ee4236a))
* **CLAUDE.md:** document unconditional OpenSLO boundary conversion ([aac90bc](https://github.com/rsionnach/nthlayer-generate/commit/aac90bce2a21ffe0f7cb56119ee57cf2c2c3c3e1))
* **claude:** repoint stale superpowers spec ref to nthlayer/ ([92b0a36](https://github.com/rsionnach/nthlayer-generate/commit/92b0a36c2ae34496f7a236600e8c8c6f1336a973))

## v0.1.0a18 (March 6, 2026)

### Build-Time Policy Engine

- **Policy engine core** (`policies/engine.py`, `policies/rules.py`, `policies/models.py`) — evaluate policies against service specs at build time
  - Required fields validation with dot-path resolution (e.g., `ownership.runbook`)
  - Tier constraint enforcement (min SLOs, deployment gates, ownership requirements)
  - Dependency rules (critical deps must have SLOs, max critical dep limits)
  - Central `policies.yaml` for org-wide defaults + per-service `PolicyRules` resource overrides
- **CLI integration** — `nthlayer validate --policies <policies.yaml>` for build-time policy evaluation
- **PolicyHandler** in orchestration system for evaluating `PolicyRules` resources during `apply`
- **SARIF rules** NTHLAYER009 (PolicyRequiredField), NTHLAYER010 (PolicyTierConstraint), NTHLAYER011 (PolicyDependencyRule)
- 63 new tests across 4 test files

### Quality Promotions

- **No D-grade or F-grade packages remain** — all packages at C or above
- `domain/` promoted to A-grade (100% coverage, fully documented)
- `core/`, `db/`, `identity/` promoted from C to B-grade
- `policies/` enters at B-grade (55 tests)
- 150+ new tests across promoted packages

### Topology Export

- `nthlayer topology export` command with JSON, Mermaid, and DOT output formats
- BFS-limited subgraph export with `--depth` and `--demo` flags
- Nord-themed styling for Mermaid and Graphviz output

### Enhanced Deploy Correlation

- 5-factor weighted scoring for deployment impact analysis (burn_rate, proximity, magnitude, dependency, history)
- Dependency-aware correlation and deployment blocking

### Service Documentation Generation

- `nthlayer generate-docs` produces README, ADR scaffold, and API docs from manifests

### CLI Smoke Test Harness

- Subprocess-level functional tests in `tests/smoke/`
- Pre-push hook runs smoke tests automatically

---

## v0.1.0a17 (February 27, 2026)

### Orchestrator Refactor

- **Phased orchestration package** (`orchestration/`) — split monolithic `ServiceOrchestrator` into modular components
  - `ResourceHandler` protocol and `ResourceRegistry` for pluggable resource types
  - `ExecutionEngine` for running generation loops with `ResultCollector` aggregation
  - `PlanBuilder` for previewing generation plans before execution
  - `ServiceOrchestrator` retained as backward-compatible facade

### Desloppify Code Quality Sweep

- **29 findings resolved** — structured logging enforcement, dead code removal, test coverage gaps
- Migrated `mock_server.py` to `tests/fixtures/`, added `conftest.py` for shared test config
- New `test_critical_models.py` and `test_verification.py` test suites
- Cleaned up demo files, renamed ad-hoc scripts to `try_` prefix
- Removed duplicate `cli/formatters/models.py`, consolidated SARIF formatter

### Deployment Detection

- **Provider-agnostic webhook handling** via `BaseDeploymentProvider` ABC
- ArgoCD, GitHub Actions, and GitLab CI/CD webhook parsers
- `DeploymentProviderRegistry` for self-registering providers
- HMAC SHA256 signature verification per provider
- FastAPI webhook endpoint: `POST /webhooks/deployments/{provider_name}`

### Policy Audit Logging

- **Immutable audit trail** for deployment gate decisions
- Domain models: `PolicyEvaluation`, `PolicyViolation`, `PolicyOverride`
- `PolicyAuditRecorder` and `PolicyAuditRepository` with fail-open error handling
- REST API: `POST /policies/{service}/override`, `GET /policies/{service}/audit`

### Harness Engineering Infrastructure

- Test harness and engineering tooling for reliability validation workflows

### Backstage Plugin

- Backstage plugin for NthLayer reliability data integration

### Alert Enhancements

- Grafana dashboard links added to alert rule annotations

### Bug Fixes

- Resolve 10 audit findings across error handling, validation, HTTP client, and metric resolution
- Lazy AWS imports (`aioboto3`, `boto3`) for CI environments without `[aws]` extras
- Skip `test_workers_handler.py` and `test_secrets.py` when `aioboto3` is not installed
- Defer SQS `JobEnqueuer` import to runtime in `api/deps.py`

### CI/CD

- MkDocs GitHub Pages workflow (`.github/workflows/docs.yml`)
- Lazy optional dependency imports via `__getattr__` pattern

---

## v0.1.0a16 (February 4, 2026)

### Intelligent Alerts Pipeline

- **`nthlayer alerts` command family** — evaluate, show, explain, test subcommands for alert management
- **AlertPipeline** — full pipeline evaluation against live or simulated budget data with notification support
- **AlertEvaluator** — rule resolution engine combining explicit and auto-generated alert rules per tier
- **ExplanationEngine** — context-aware budget explanations with technology-specific investigation actions
- **Alert simulation** — `nthlayer alerts test --simulate-burn 80` to preview what would fire at a given burn level
- **Multiple output formats** — table, JSON, YAML, and Markdown output for CI/CD integration
- Exit codes for CI/CD: 0=healthy, 1=warnings, 2=critical

### OpenSRM Phase 4: Contract & Dependency Validation

- **Contract registry** (`ContractRegistry`) — file-based registry that scans directories for manifest contracts, enabling cross-service validation (spec 11.3 Optional)
- **Dependency expectation validation** — warns when a dependency's expected availability exceeds the provider's published contract (spec 11.3 Recommended)
- **Transitive feasibility check** — warns when a service's contract availability is mathematically infeasible given its critical dependency chain (serial chain model, spec 11.3 Optional)
- **Template resolution** — OpenSRM templates are now resolved and deep-merged before parsing, with service-wins override semantics (spec 8.3)
- **Circular template detection** — templates that reference other templates are detected and warned about (spec 8.3.4 no-chaining rule, spec 11.2 Recommended)
- **Contract validation wired into validator** — `validate_service_file()` now runs `validate_contracts()` for OpenSRM files and accepts an optional `ContractRegistry` for cross-service checks
- **CLI `--registry-dir` flag** — `nthlayer validate --registry-dir <dir>` enables dependency and transitive feasibility validation against a directory of manifests
- **`metadata.template` passed through** in OpenSRM parser (previously parsed but not stored on manifest)

All new validation produces warnings (not errors) per spec Recommended/Optional priority.

#### Bug Fixes

- Fix policy evaluator parentheses regex matching function-call arguments

#### Dependencies

- Update rich from <14.0.0 to <15.0.0
- Update cachetools requirement
- Update mangum requirement
- Update python-json-logger requirement
- Update langchain from <0.4.0 to <1.3.0
- Resolve yanked numpy 2.4.0 in lockfile

#### CI

- Bump actions/checkout from 4 to 6
- Bump github/codeql-action from 3 to 4
- Bump peter-evans/create-pull-request from 5 to 8

---

## v0.1.0a15 (January 30, 2026)

### OpenSRM: Service Reliability Manifest Format

- **New format: `apiVersion: srm/v1`** - Declarative service reliability manifests
  - Unified `ReliabilityManifest` internal model that both OpenSRM and legacy NthLayer formats normalize to
  - OpenSRM YAML parser with validation for all spec sections
  - Format auto-detection loader — existing legacy files continue to work
  - Support for 7 service types: api, worker, stream, ai-gate, batch, database, web
  - AI gate services with judgment SLOs (reversal rate, calibration, feedback latency)
  - Deployment gates: error budget, SLO compliance, recent incidents
  - External contracts with internal SLO margin validation
  - Example manifests for all service types in `examples/opensrm/`

- **Generator migration to ReliabilityManifest** - All generators now accept both formats
  - `generate_alerts_from_manifest()` — alert generation from manifest
  - `generate_sloth_from_manifest()` — Sloth SLO spec generation from manifest
  - `ManifestDashboardBuilder` — Grafana dashboard generation from manifest
  - `generate_loki_alerts_from_manifest()` — Loki alert generation from manifest
  - `recommend_metrics_from_manifest()` — metric recommendations from manifest
  - Recording rules manifest builder adapter
  - Shared `extract_dependency_technologies()` helper consolidating duplicated logic
  - `ReliabilityManifest.as_service_context()` factory for backward compatibility

- **CLI migration to `load_as_legacy()` bridge** - All CLI commands now work with OpenSRM files
  - `load_as_legacy()` bridge function auto-detects format and routes to correct parser
  - OpenSRM files: `load_manifest()` → `as_service_context()` + `as_resources()`
  - Legacy files: direct `parse_service_file()` fallback for full compatibility
  - `ReliabilityManifest.as_resources()` converts SLOs, dependencies, and PagerDuty to Resource objects
  - All 17 CLI commands migrated (`validate`, `plan`, `generate-dashboard`, `generate-alerts`, etc.)
  - All generators, orchestrator, and portfolio aggregator migrated
  - `parse_service_file()` remains available for direct import (non-breaking)

- **`nthlayer migrate`** - CLI command to convert legacy format to OpenSRM

#### Bug Fixes

- Fix `recommend_metrics` returning `slo_ready=True` when no metric template found
- Add logging to sloth generator exception handlers (previously silent)
- Warn on invalid dependency criticality values in OpenSRM parser and legacy loader
- Fix dependency dashboard panels using application service name instead of exporter service name in PromQL queries (e.g. `service="postgresql"` instead of `service="payment-api"`)
- Fix intent resolution producing empty guidance panels when no MetricResolver configured; now uses first candidate metric name as fallback
- Fix gauge panels missing min/max; only set explicit max for percent/percentunit units
- Fix queue dependencies silently dropped in dashboard builder — Kafka, RabbitMQ, etc. now generate panels
- Fix validator rejecting legacy type aliases (`background-job`, `pipeline`)
- Add Redpanda as template alias for Kafka (wire-compatible)
- Fix `ServiceContext` type annotation in sloth `convert_to_sloth_slo`
- Remove unused `Contract` import from loader
- Fix f-strings without placeholders in OpenSRM parser
- Fix mypy type errors in sloth indicator dict and alerts routing argument

### Reliability Scorecard Calculator

- **`nthlayer scorecard`** - Per-service reliability scores (0-100)
  - Weighted score components: SLO Compliance (40%), Incident Score (30%), Deploy Success Rate (20%), Error Budget Remaining (10%)
  - Score bands: EXCELLENT (90+), GOOD (75-89), FAIR (50-74), POOR (25-49), CRITICAL (0-24)
  - Team aggregation with tier weighting (tier-1: 3x, tier-2: 2x, tier-3: 1x)
  - Output formats: table, json, csv
  - `--by-team` flag for team-level view
  - Exit codes for CI/CD: 0=excellent/good, 1=fair, 2=poor/critical
  - 36 tests with 100% coverage on core module

#### Dependencies

- Update httpx from <0.28.0 to <0.29.0
- Update pytest from <9.0.0 to <10.0.0
- Update respx from <0.22.0 to <0.23.0
- Update pytest-asyncio requirement

---

## v0.1.0a14 (January 18, 2026)

### CI/CD Proliferation, SLO Ceiling Validation & Metrics Recommendation Engine

This release adds three major features for production reliability enforcement.

#### New CLI Commands

- **`nthlayer recommend-metrics`** - Metrics recommendation based on service type
  - 7 service type templates: api, grpc, worker, queue-consumer, database-client, gateway, cache
  - Runtime-specific metrics: Python, JVM, Go, Node.js
  - Prometheus metric discovery with 50+ alias mappings
  - Integration with official `opentelemetry-semantic-conventions` package
  - `--check` flag to validate against live Prometheus
  - `--show-code` flag for instrumentation snippets

- **`nthlayer validate-slo-ceiling`** - SLO ceiling validation
  - Validates SLO targets don't exceed what dependencies can support
  - Calculates maximum achievable availability based on dependency SLAs
  - Warns when SLO targets are unrealistic given dependency constraints

#### CI/CD Integration

- **Output formatters** for CI/CD pipelines
  - GitHub Actions annotations (`--format github`)
  - GitLab CI reports (`--format gitlab`)
  - JSON output (`--format json`)
  - Quiet mode (`-q`) to suppress non-essential output

- **GitHub Action** workflow for automated validation
  - Ready-to-use action at `.github/actions/nthlayer-validate`

#### Internal

- Renamed `metrics.py` to `cloudwatch.py` to avoid module naming conflict
- Added `opentelemetry-semantic-conventions` as dependency
- 96% test coverage on the metrics module

---

## v0.1.0a13 (January 14, 2026)

### Alert Template Sync & Bug Fixes

This release adds automated alert template synchronization from the awesome-prometheus-alerts community repository, plus several bug fixes.

#### New Features

- **Alert Template Sync** - Automated synchronization from [awesome-prometheus-alerts](https://github.com/samber/awesome-prometheus-alerts)
  - `scripts/sync_awesome_alerts.py` - Sync script with auto-fix for common template bugs
  - New `AlertValidator` class for template validation and repair
  - Fixes label references, syntax issues, and common template errors
  - GitHub Action workflow for scheduled sync (`.github/workflows/sync-awesome-alerts.yml`)

#### Bug Fixes

- **Dashboard generation** - Fix `$service` variable replacement (now uses actual service name)
- **CLI** - Add `--prometheus-url` option to dashboard commands
- **Recording rules** - Align metric name with drift analyzer expectations
- **CLI version** - Use `importlib.metadata` for single source of truth

#### Internal

- Migrated issue tracking to proper `bd` CLI workflow
- Updated CLAUDE.md with beads usage documentation

---

## v0.1.0a12 (January 12, 2026)

### Phase 2 Complete: Dependency Intelligence & Service Discovery

This release completes Phase 2 (Dependency Intelligence) and Phase 2.5 (Service Discovery Providers), adding comprehensive service dependency analysis, ownership resolution, and multi-provider discovery.

#### New CLI Commands

- **`nthlayer identity`** - Service identity resolution and normalization
  - `identity resolve <name>` - Resolve service to canonical name
  - `identity list` - List known service identities
  - `identity normalize <name>` - Show normalization steps
  - `identity add-mapping` - Add custom identity mappings

- **`nthlayer ownership`** - Multi-source ownership attribution
  - Queries Backstage, PagerDuty, CODEOWNERS, Kubernetes labels
  - Confidence-based resolution when sources disagree
  - Shows on-call contact and escalation path

- **`nthlayer validate-slo`** - SLO metric existence validation
  - Validates SLO metrics exist in Prometheus before deployment
  - Checks recording rule dependencies
  - Label consistency validation

#### Enhanced Commands

- **`nthlayer deps`** - Now supports multiple providers
  - Backstage catalog integration
  - Kubernetes service discovery
  - Prometheus metric-based inference
  - DOT graph output format

- **`nthlayer blast-radius`** - Improved impact analysis
  - Multi-provider dependency traversal
  - Configurable depth analysis
  - Risk scoring with exit codes

#### New Dependency Providers (Phase 2.5)

- **Backstage** - Catalog API integration for service relationships
- **Kubernetes** - Service/Deployment label-based discovery
- **Consul** - Service catalog, health checks, Connect intentions
- **Zookeeper** - Curator-style service discovery
- **etcd** - Key-value prefix-based discovery

#### New Ownership Providers

- **Backstage** - `spec.owner` from catalog entities
- **PagerDuty** - Escalation policy owners, on-call schedules
- **Kubernetes** - `team`/`owner` labels on resources
- **CODEOWNERS** - GitHub/GitLab code ownership files
- **Declared** - Explicit `service.team` in service.yaml

#### Developer Experience

- **Pre-push hooks** - Tests run automatically before `git push`
- `make pre-commit-install` now installs both commit and push hooks
- `make setup` includes hook installation for new developers

#### Documentation

- New command documentation: deps, blast-radius, ownership, identity, validate-slo
- Updated CLI reference with all Phase 2 commands
- Dependencies section added to docs navigation

#### Stats Update

- **Tests:** 2821 passing
- **New CLI commands:** 4 (identity, ownership, validate-slo + subcommands)
- **Dependency providers:** 5 (Backstage, Kubernetes, Consul, Zookeeper, etcd)
- **Ownership providers:** 5 (Backstage, PagerDuty, Kubernetes, CODEOWNERS, declared)

---

## v0.1.0a11 (January 9, 2026)

### Security Release + Phase 1 & 2 Features

This release includes critical security fixes and two major feature phases.

#### Security Fixes
- **urllib3** CVE-2025-24810: Decompression-bomb bypass on redirects (2.6.2 → 2.6.3)
- **langgraph-checkpoint** RCE in JsonPlusSerializer (2.1.2 → 3.0.1 via langgraph 1.0)
- **ecdsa** Minerva timing attack: Removed entirely (python-jose → PyJWT migration)

#### Phase 1: Drift Detection
- **`nthlayer drift`** - Analyze SLO reliability trends over time
- Detects degradation, improvement, and oscillation patterns
- Statistical significance with confidence intervals
- Risk scoring based on pattern severity
- Demo mode with `--demo` flag

#### Phase 2: Dependency Intelligence
- **`nthlayer deps`** - Discover service dependencies from Prometheus metrics
- **`nthlayer blast-radius`** - Calculate deployment risk based on downstream dependents
- **Identity resolution module** - Service name normalization across providers
- Supports HTTP, gRPC, database, Redis, and Kafka dependency patterns
- Exit codes for CI/CD gates (0=low, 1=medium, 2=high risk)

#### Code Quality
- Test coverage expanded to 91% (2564 tests)
- Migrated from pip to uv for faster dependency management
- JWT authentication migrated from python-jose to PyJWT

---

## v0.1.0a10 (January 8, 2026)

### PyPI Release
- Version bump for PyPI publication
- No functional changes from a9

---

## v0.1.0a9 (January 7, 2026)

### Test Coverage & Core Improvements

#### Test Coverage
- Expanded test coverage from ~70% to 91%
- Added comprehensive tests for all CLI commands
- Integration tests for end-to-end workflows

#### Core Module
- New `src/nthlayer/core/` module for shared functionality
- Optimized orchestrator for better performance
- Improved configuration loading

#### Documentation
- Updated roadmap with 4-phase technical structure
- Simplified documentation structure

---

## v0.1.0a8 (December 21, 2025)

### Code Quality & CI/CD Improvements

#### Type Safety
- **Mypy errors fixed**: 142 → 0 type errors across all modules
- Full type annotation coverage in core modules

#### CI/CD Enhancements
- **Security scanning**: pip-audit for vulnerability detection
- **Dependabot integration**: Automated dependency updates
- **Pre-commit hooks**: ruff lint, mypy, pytest (pre-push)
- **Self-check validation**: NthLayer validates its own example specs

#### GitHub Actions Updates
- actions/checkout v4 → v6
- actions/cache v4 → v5
- actions/setup-python v5 → v6

#### Documentation
- **Architecture diagrams**: Mermaid diagrams with Iconify icons
- **Tech stack documentation**: Comprehensive module and component docs
- **Technology templates reference**: Exporter requirements and metrics documentation

#### Dependencies Updated
- ruff <0.5.0 → <0.15.0
- structlog 25.x → 26.x
- rich 14.x → 15.x
- mypy 1.11 → 1.20
- aioboto3 13.x → 16.x

#### CLI Fixes
- Questionary prompt styling improvements
- Service type to template mapping fix
- check-deploy latency SLO handling

---

## v0.1.0a7 (December 12, 2025)

### Reliability Shift Left - Major Release

This release establishes NthLayer as the **Reliability Shift Left** platform with comprehensive validation and deployment gates.

#### New Commands
- **`nthlayer verify`** - Contract verification: check declared metrics exist in Prometheus
- **`nthlayer validate-spec`** - OPA/Rego policy validation for service specs
- **`nthlayer validate-metadata`** - Prometheus rule metadata validation (labels, URLs)
- **`nthlayer check-deploy`** - Deployment gates based on error budget status

#### CLI First-Run Experience
- **Styled welcome message** when running `nthlayer` with no arguments
- Shows Quick Start commands, Key Commands, and documentation link
- ASCII banner with Nord colors in interactive terminals

#### Documentation Overhaul
- **Generate/Validate/Protect** structure for docs site
- New pages: CI/CD integration, Mimir support, deployment gates, shift-left concepts
- Nord color palette for docs site (dark/light mode)
- 5 new VHS demo GIFs

#### CI/CD Integration Examples
- GitHub Actions workflow
- GitLab CI template
- ArgoCD deployment gate hook
- Tekton pipeline task

#### Mimir Integration
- `nthlayer apply --push-ruler` supports Mimir/Cortex Ruler API
- Multi-tenant rule management

#### Policy Validation
- OPA/Rego policies for service specs (`policies/service.rego`, `slo.rego`, `dependencies.rego`)
- Conftest integration for CI/CD policy checks

---

## v0.1.0a6 (December 8, 2025)

### Complete CLI Styling with Nord Color Palette

- **New UX Module** (`src/nthlayer/cli/ux.py`) - Hybrid Charm/Rich module with Nord colors
- **ASCII Banner** - Blocky NTHLAYER banner on `--version` and no-command
- **Unicode Symbols** - Clean ✓✗⚠ℹ symbols instead of emojis (universal terminal support)
- **Nord Color Palette** - Frost blue headers, Aurora success/warning/error, Snow Storm muted text
- **Environment-Aware** - Detects CI/CD, respects NO_COLOR/FORCE_COLOR standards
- **Rich Tables** - Colored tables for portfolio and validation output
- **Styled All 19 Commands** - Consistent styling across entire CLI

### Demo GIFs
- Hero GIF with ASCII banner
- All 4 demo GIFs regenerated with new styling

---

## v0.1.0a2 (December 5, 2025)

### Code Quality - DRY Cleanup (~3,860 lines removed)
- **Phase 1**: Removed duplicate dashboard builders (`builder.py` → `builder_sdk.py`) and 6 legacy template files (~2,900 lines)
- **Phase 2**: Extracted secret backends to plugin system with lazy loading (~90 lines net reduction)
- **Phase 3**: Removed deprecated reslayer demo functions (~869 lines)

### New Features
- **SLO Portfolio command** - `nthlayer portfolio` for org-wide reliability view
- **Portfolio health scoring** - Tier-based weighting (tier-1: 3x, tier-2: 2x, tier-3: 1x)
- **Portfolio insights** - Actionable recommendations for SLO improvements

### Roadmap Updates
- Added Loki integration to roadmap (Phase 2.5)
- Added AI/ML service templates to roadmap
- Updated positioning: complementary to PagerDuty (not competitive)

### Improvements
- Modular secrets package with lazy-loaded cloud backends
- Faster startup (cloud backends only imported when needed)
- Cleaner CLI without redundant commands

---

## v0.1.0a1 (December 3, 2025)

Initial alpha release with core functionality.

---

## Pre-release

### Phase 4: PagerDuty Integration (December 2025)

### Complete PagerDuty Integration
- **Tier-based escalation policies** - Critical (5/15/30min), High (15/30/60min), Medium (30/60min), Low (60min)
- **Auto-creates resources** - Teams, Schedules (primary/secondary/manager), Escalation Policies, Services
- **Team membership** - API key owner automatically added as team manager
- **Support models** - self, shared, sre, business_hours with routing labels
- **Event Orchestration** - Alert routing for shared/sre support models
- **Alertmanager config** - Auto-generated with PagerDuty receiver, tier-based timing
- **Official SDK** - Uses `pagerduty.RestApiV2Client` (not bespoke HTTP client)
- **Resilient setup** - Continues creating resources even if some fail
- 38+ tests for PagerDuty and Alertmanager modules

### CLI Improvements
- Clean one-line per resource type output
- Verbose mode (`--verbose`) for file list and details
- Warnings grouped at end
- Removed cluttery box drawing

### Phase 3: Observability Suite (December 2025)

### Phase 3D: Polish & Documentation
- Added dashboard customization (--full flag for 28+ panels)
- Created comprehensive observability guide (500 lines)
- Updated README and presentations
- 84/84 tests passing

### Phase 3C: Recording Rules
- Implemented Prometheus recording rules generation
- 20+ pre-computed metrics per service
- CLI command: `generate-recording-rules`
- 10x dashboard performance improvement

### Phase 3B: Technology Templates
- Created 4 technology templates (40 panels total)
- PostgreSQL (12 panels), Redis (10), Kubernetes (10), HTTP/API (8)
- Template registry system
- Dashboards improved from 6 → 12 → 28 panels

### Phase 3A: Dashboard Foundation
- Implemented Grafana dashboard generation
- Dashboard models and builder
- CLI command: `generate-dashboard`
- 6-12 panels per service with SLO, health, and technology metrics

### Weeks 7-8: Multi-Environment Support

- Multi-environment configuration system (dev, staging, prod)
- Environment-specific overrides
- Auto-detection from 12+ CI/CD sources
- Variable substitution (${env}, ${service}, ${team})
- CLI commands: `list-environments`, `diff-envs`, `validate-env`

### Weeks 1-6: Foundation

### Alert Generation
- 400+ battle-tested alert rules from awesome-prometheus-alerts
- Auto-generated alerts for PostgreSQL, Redis, MySQL, MongoDB, Kafka, etc.
- CLI command: `generate-alerts`

### Core Features
- SLO generation from service specifications
- PagerDuty integration with auto-service creation
- Prometheus integration for error budget tracking
- Deployment correlation and gates
- Custom template system
- CLI with 10 commands

## Stats

- **Commands:** 30+ total
- **Tests:** 3,364 passing
- **Documentation:** 30,000+ words
- **Dashboard Panels:** 50+ in template library
- **Alert Rules:** 580+
- **Technology Templates:** 21 technologies supported
