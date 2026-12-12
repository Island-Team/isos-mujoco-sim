# Develop and verify the package

[中文](../docs_cn/development_cn.md) · [Docs](README.md)

Use C++20 and the root CMake and formatting configuration. `src/mujoco/` owns the native scene engine; `src/isos/` owns its service; `src/plugin/` owns the EOS adapter; `robocasa_core/` and `tools/robocasa_worker.py` own the Python hardware boundary and isolated service. `tools/nodes.py` and `tools/bundle.py` declare and package both services.

## Development workflow

Create a focused `fix/`, `test/`, `docs/`, or `refactor/` branch from the confirmed integration target and preserve unrelated changes. Before changing public behavior, update its owning node, package, or core contract, implementation, fixtures, examples, and both languages together. Follow [shared publication rules](conventions.v2.0.0.md#change-and-release-workflow) for independent review, PR, testing branch, merge, and cleanup; local checks do not publish a package.

For a new device or scene, define the problem and supported capability, then update `tools/catalog.py` or `tools/nodes.py`, service handling, adapter translation, package configuration, and the owning reference. Preserve EOS Dispatcher admission and Stop proof, exact version identities, isolated native/RoboCasa devices, and evaluator privacy. Check build, installed package, runtime, and test callers before removing a component.

## Routine checks

Use the actual local MuJoCo installation and keep complete command output under ignored `data/test/<run-id>/`. The Ubuntu 22.04 profile and host requirements are described in [start](start.md#ubuntu-2204-builds).

```sh
cmake -S . -B build -DMUJOCO_ROOT=/absolute/path/to/mujoco-3.3.1
cmake --build build -j4
ctest --test-dir build --output-on-failure
python3 tests/catalogtest.py
python3 tests/nodes.py
python3 tests/release.py
python3 tests/config_modes.py
python3 tests/build_env.py
python3 tests/fixtures/strict_socket/check.py
python3 tests/fixtures/strict_stop_lane/check.py
python3 tools/check_docs.py --all
git diff --check
```

Run `clang-format --dry-run --Werror` on changed C++ files using the root formatting configuration. Python hardware changes need stubbed unit tests: `PYTHONPATH=. .local/robocasa-venv/bin/python -m unittest discover -s tests -p 'robocasahardware.py' -v`; use `robocasarecord.py` for record/replay changes and `robocasaworker.py` for the private worker. Standard payload changes also require `tests/eos_contracts.py` against the selected IsOS profile binary and built plugin. Exercise success, rejection, service failure, and Stop at the changed real boundary. The full replay procedures above require prepared simulation dependencies and establish only their stated scope.

The documentation checker validates relative files and section anchors in both trees, root guides, source READMEs, and fixture READMEs. For a docs-only change, run it, both frozen design checkers, and relevant declaration checks; a layout migration does not qualify a new runtime or release. Keep the shared conventions byte-for-byte aligned with their upstream version when moving them.

## Documentation rewrite verification 20 November 2026

The documentation checker, frozen R05/R06 checks, `tests/catalogtest.py`, `tests/nodes.py`, `tests/release.py`, `tests/config_modes.py`, `tests/build_env.py`, and `git diff --check` passed using the commands above. Link checking covered 46 Markdown files with zero broken relative links; the two language trees each contain 19 pages with matching paths, and shared conventions moved without byte changes. R05/R06 checked 31/48 frozen cases; catalog, node, release, and configuration tests passed 8/17/1/2 cases respectively, and build-environment isolation passed. `python3 -m py_compile tools/check_docs.py tests/fixtures/strict_socket/check.py tests/fixtures/strict_stop_lane/check.py` also passed. Complete commands and output are under ignored `data/test/20261120-docs-rewrite/`. This change verifies documentation and declaration boundaries; it does not rerun CTest, real Gym, or managed package qualification, or publish a package.

On 2026-11-21, the same documentation, frozen matrix, declaration, configuration, build-environment, Python compilation, and whitespace checks passed again after rebasing onto the current `master`. Complete output is under ignored `data/test/20261121-commit-merge/`. This remains documentation and declaration verification; no runtime or release qualification was rerun.

<a id="full-interface-replay"></a>
## Full interface replay

This replay checks the native simulator and the isolated RoboCasa service at their separate hardware boundaries. A copied MJCF changes the native model name while retaining the licensed mesh assets and declared benchmark profile. The native replay starts the package executable in strict mode with a live X11 GUI, checks camera, base, arm, and gripper health and observations, rejects an out-of-range movement, moves base, arm, and gripper, proves Stop on the companion socket, rejects a stale movement, and confirms child and socket cleanup. The test exits on its own.

```sh
python3 tests/full_interfaces.py build/eos-mujoco-sim assets/scene.xml \
  data/test/<run-id>/native --gui
```

RoboCasa uses the upstream Gym environment rather than the native C++ engine. Install the pinned full object assets with `./tools/robocasasetup.sh --full` before testing fixed kitchens. The three-kitchen harness records three bounded actions in each of `1:1`, `2:2`, and `3:3`, shows each live camera GUI, closes it after the final frame, then replays the exact actions without a window and compares the result. Its files stay under ignored `data/test/`.

Asset setup prints each archive's cached, download, and extraction state to the terminal. During a download it reports bytes received and, when the server supplies the length, the total and percentage about every five seconds. Interrupted `.part` downloads resume when the server supports byte ranges.

```sh
python3 tests/full_robocasa.py .local/robocasa-venv/bin/python \
  tools/robocasahrun.py data/test/<run-id>/robocasa
```

For the package boundary, run IsOS `pkg check` with a native and a RoboCasa full-preset graph pinned to the candidate version and a local package TOML. That check rebuilds and verifies exact bytes, applies each graph, exercises admitted observations and commands, rejection, service failure, Stop, and socket cleanup. `tests/package_logs.py <check-output>` then verifies that IsOS captures each package service's ready line as `package_service_output` with its package identity, instance, stream, and run ID, and that EOS records use the same run ID. IsOS owns the JSONL envelope and durable log pools; the package writes only bounded service output. Use the IsOS [log guide](https://github.com/Island-Team/isos-p/blob/master/docs/isos/core/logger.md) when that sibling checkout is available.

```sh
ISOS_AETHER_BIN_DIR=<isos-build-directory> isos pkg check \
  --source "$PWD" --version <candidate-version> --output <empty-output-directory> \
  --graph <native-graph.json> --graph <robocasa-graph.json> \
  --package-config <local-package.toml>
python3 tests/package_logs.py <check-output-directory>
```

## IsOS-managed renderer and Stop verification

Use the full interface replay above with `ISOS_LOG_DETAIL=verbose` when checking package stdout via `python3 tests/package_logs.py <check-output>`. For the RoboCasa graph, select `services.robocasa.render_backend = "glx-software"` and launch IsOS with access to the X11 display. The replay exercises observations, accepted and rejected commands, confirmed Stop, and service socket cleanup for both backends.

The desktop acceptance run used a copy of the existing RoboCasa graph with its four 1280 × 720 camera settings. With the candidate package selected, Check and Apply succeeded, EI and EOS acknowledged Run, a camera frame arrived, and both owners confirmed Stop. Evidence is under ignored `data/test/current-isos-interfaces/`.

<a id="node-interface-verification"></a>

## Node interface layer verification, 12 December 2026

The IsOS 0.2.2 manager ran the two-graph `isos pkg check` from [Full interface replay](#full-interface-replay) in an isolated directory against committed MuJoCo source `a4f53a2`. `isos pkg verify` passed for that exact archive. Both saved graphs passed Apply and the managed observation, command, and Stop replays. Evidence stays in ignored `data/test/20261212-node-interface-layer/`. The package remains a local candidate.

`cmake --build .local/package-build --target mujoco-eos-node eos-mujoco-sim -j2`, 19 plugin, strict socket, Stop, and RoboCasa CTests, three package archive CTests, and the native full-interface script passed. With the selected Aether checkout's Python, `tools/check_sdk.py` passed seven node declarations, 28 EOS graph admission cases, and 15 EI payload descriptor checks. `tests/robot_graph.py --isos-root <aether-checkout>` passed the saved node schema and snapshot resource mapping checks.

<a id="hardware-declaration-verification"></a>
## Hardware declaration verification

Run `python3 tests/nodes.py` and `python3 tests/robot_graph.py --isos-root <isos-checkout>` to check that the group declarations drive the preset and discovered-graph interfaces. Run `tools/check_sdk.py` with the selected IsOS checkout, EOS binary, and freshly built plugin. Its EOS admission check covers the default actuator inputs, native arm `pose`, RoboCasa arm `mode`, RoboCasa base `twist`, and rejection of a second Dispatcher part claiming the same arm. Use the [full interface replay](#full-interface-replay) to verify runtime behavior and Stop.

On 13 December 2026, all 37 CTests and the SDK check passed, including 36 graph admission cases. IsOS 0.2.2 qualified the exact archive built from source commit `ef6921e` with the native graph and a freshly discovered PandaOmron RoboCasa graph. Both runs confirmed Stop. `tests/package_logs.py` correlated each service readiness record with EOS and the admitted run receipt in the retained logs. Archive SHA-256 is `1f72f313fe5531bcfa3641b37824885a73c4acf3b37edc0124553593373c49af`. Replay evidence is under ignored `data/test/20261213-hardware-node-declarations/`.

<a id="interaction-route-todo"></a>
## Interaction route acceptance TODO

The package declares publisher, subscriber, and service roles explicitly. The EOS SDK check verifies those declarations. The remaining work tracks composed owner routes.
- [ ] Extend the composed owner replay to deliver a captured frame through the admitted subscriber route and Stop while capture is pending. Use `python3 tests/full_interfaces.py build/eos-mujoco-sim assets/scene.xml data/test/<run-id>/native --gui` as the existing service-boundary baseline, then add owner-route assertions; this baseline alone does not prove the future route.
- [ ] Reject unavailable services, stale run/revision, wrong devices, malformed frames, blocked consumers, and missing routes; verify movement still requires Dispatcher admission and uncertain commands are not replayed under new IDs.
- [ ] Update both languages and save complete cross-owner evidence before describing the route as supported.

## Robot body candidate verification, 22 November 2026

The 0.2.8 body migration uses `PYTHONPATH=. .local/robocasa-venv/bin/python -m unittest discover -s tests -p 'robotbody.py' -v` for multi-arm discovery, absent observations, prismatic torso channels, unknown absolute controls, scaled-neutral rejection and Stop fencing; the existing hardware and worker suites remain required. `tools/robot_graph.py` produces concrete graph fragments from the actual controller manifest.

On the prepared pinned runtime, the PandaOmron smoke read all seven selected devices (three cameras, arm, gripper, base and torso), submitted each of the four control kinds, retried identities without duplicate steps and obtained `stopped` on the dedicated Stop boundary. CMake Release and all 35 CTests passed, including native plugin, strict socket and Stop tests. The selected fixed-base `Panda` could not load the pinned kitchen: upstream reset requires `mobilebase0_joint_mobile_yaw`; it is not advertised as a verified configuration. Stub multi-arm tests do not qualify every upstream robot or missing optional model/IK dependency. Complete logs and generated manifests are retained locally under ignored `data/test/20261122-body/`. The package remains an unpublished local candidate; full EI model-driven behavior is separate from hardware qualification.

`python3 tests/plugin_body.py build/libmujoco-eos-node.so` additionally passed the native adapter boundary: mixed metre/radian torso channels, duplicate names and invalid units rejected, changed manifest digest refused at readiness.

The final candidate from source `c496ca0` passed `isos pkg check --source "$PWD" --version 0.2.8 --output <empty-output> --graph <full-native-graph> --graph <full-discovered-RoboCasa-graph> --package-config <private-package.toml>` with current `ISOS_AETHER_BIN_DIR`, `ISOS_EI_BIN_DIR` and `MUJOCO_ROOT`. Both complete service graphs passed exact Apply, readiness, typed observations/commands, stale and changed-identity rejection, child failure, confirmed Stop and socket cleanup. `python3 tests/package_logs.py <check-output>` passed both mandatory manager/EOS log identities after correcting the manager replay's service-scoped log path. Evidence is under ignored `data/test/20261122-body/qualification-final/`; `check.json` records `qualified:true`, archive SHA-256 `375ef3865871a91677a074b767bfc635189966ed839168411f919ee6c8825d43` and qualification SHA-256 `b192a87f467985ae1250c570b139b9e28efe3cda5483d074207634ecb74a3655`. This verifies a local candidate, not release publication or autonomous task success.

Camera node verification, 23 November 2026: run `python3 tests/nodes.py`, `PYTHONPATH=. .local/robocasa-venv/bin/python tests/robotbody.py`, `python3 tests/robocasaworker.py`, and `.local/robocasa-venv/bin/python tests/camera_views.py --assets ABSOLUTE_ASSETS`. The CMake build and all 35 CTest cases passed. Real PandaOmron rendering produced three agent views plus an independent free view, each 1280 × 720 RGB. Evidence is retained under ignored `data/test/20261123-camera-node/`; this does not publish the candidate.

The camera candidate additionally passed `python3 tests/eos_contracts.py --eos-profile <current-aether-profile> --plugin .local/package-build/libmujoco-eos-node.so --output <evidence>/eos-contracts` (seven types, 21 graph admission cases and nine payload schemas). Run `ISOS_AETHER_BIN_DIR=<current-bins> ISOS_EI_BIN_DIR=<ei-bin> MUJOCO_ROOT=<local-mujoco> isos pkg check --source "$PWD" --version 0.2.8 --output <empty-short-output> --graph <native.nodes.json> --graph <robocasa.nodes.json> --package-config <private-package.toml>` and `python3 tests/package_logs.py <check-output>`. Use a short real isolated home/output path for Unix sockets, and the current EOS build supporting declared camera cadence and bounded image output. The cadence declaration uses supported `positive_integer` settings, 1–60 Hz. Both real service graphs passed; exact hashes are in the [package qualification record](package.md#camera-candidate-qualification-23-november-2026).

Virtual camera control verification, 23 November 2026: `cmake --build build -j2`, `ctest --test-dir build --output-on-failure` (35/35), `python3 tests/native_camera.py build/eos-mujoco-sim "$PWD/assets/scene.xml"`, `python3 tests/robocasaworker.py` (15 tests), `PYTHONPATH=. .local/robocasa-venv/bin/python tests/robotbody.py` (10 tests), and `.local/robocasa-venv/bin/python tests/camera_views.py --assets "$PWD/.local/robocasa/robocasa/models/assets"` passed. Native real JPEG and real RoboCasa RGB renders changed after spectator yaw/position updates; RoboCasa agent pixels remained unchanged. Capability probing, stale generations, malformed requests, release and worker Stop rejection were checked. Evidence: ignored `data/test/20261123-monitor-camera/`. The source candidate remains 0.2.8 and is not released. Browser session fencing remains EOS/UI verification.

Spectator row-origin regression, 24 November 2026: `PYTHONPATH=. .local/robocasa-venv/bin/python tests/robotbody.py` passed 11 tests, including asymmetric cached RGB rows; `python3 tests/robocasaworker.py` passed 15 tests. `.local/robocasa-venv/bin/python tests/camera_orientation.py` rendered real MuJoCo red/blue landmarks: the high red landmark was above the low blue landmark, and +10° pitch moved red screen Y from 59.77 to 112.29 px (downwards), proving an upward view. `.local/robocasa-venv/bin/python tests/camera_views.py --assets "$PWD/.local/robocasa/robocasa/models/assets"` passed real PandaOmron acquire-to-same-pose continuity and unchanged agent-camera checks. Evidence: `data/test/20261123-monitor-camera/{orientation.txt,robocasa-render-orientation.txt,body-orientation.txt,worker-orientation.txt}`. This corrects bottom-up raw rows entering only the direct control cache; no camera coordinate or UI sign changes were needed.

Free-camera recovery verification, 30 November 2026: the isolated candidate restores the previously implemented camera commits `e0d3d3a`, `6aee92d` and `cd8c77f` onto the current source. `python3 tests/nodes.py` (20 tests), `python3 tests/robocasaworker.py` (16 tests), `PYTHONPATH=. <robocasa-python> tests/robotbody.py` (12 tests), `<robocasa-python> tests/camera_orientation.py`, `python3 tools/check_docs.py --all`, and `python3 tests/eos_contracts.py --eos-profile <current-aether-profile> --plugin <build>/libmujoco-eos-node.so` passed (seven types, 21 graph admission cases, 10 schemas). A Release build containing the preserved local command-result changes passed `ctest --test-dir <build> --output-on-failure -R 'native-camera-size|engine-test|robocasa-worker-contract|strict-socket$|strict-stop-lane$'` (five tests). Selected-camera rejection, stale generation, malformed requests, Stop/fault rejection, render rollback and native command-result checks passed. Complete evidence is under ignored `data/test/free-camera-control/`. This is a local candidate, not a package release or a full deployment Run.

## SDK wrapper verification

### Hardware alignment audit, 5 December 2026

MuJoCo source `2385390f07c7654fe86b03ba2aa8aa0dba239ede` was checked against explicitly selected IsOS `56b84dcc5df9944f1cee3a894b7e0dc5ab4b3e02`. The hardware ABI headers are byte-identical. The seven contributed node declarations pass the selected node schema; all thirteen used datatype descriptors, including the declaration-only receipt, resolve through the selected source's canonical catalog and compose through `DataTypeRegistry`. The sixteen JSON examples in the camera, base, manipulator and gripper EN/CN references pass JSON Schema validation, reject an extra top-level field, and match their translations. No runtime interface change was required by these checks. A passing example does not prove that the running plugin emits or accepts the same payload.

Using the selected checkout's prepared `ei/.venv/bin/python`, `tests/check_sdk.py --isos-root <selected-isos>` (3 tests), `tests/robot_graph.py --isos-root <selected-isos>` (4), `tests/nodes.py` (20) and `tests/robocasaworker.py` (16) passed. `PYTHONPATH=. .local/robocasa-venv/bin/python tests/robotbody.py` passed 12 stubbed tests. `python3 tools/check_docs.py --all`, `python3 tests/fixtures/strict_socket/check.py` and `python3 tests/fixtures/strict_stop_lane/check.py` passed; the frozen matrices are static evidence only. Worker tests require local Unix sockets; the sandbox denied these operations, and the same suite passed outside that restriction. Logs and the supplemental audit helper are retained under ignored `data/test/20261205-hardware-alignment/`; rerun the helper with `<selected-isos>/ei/.venv/bin/python data/test/20261205-hardware-alignment/audit.py --isos-root <selected-isos>` in this prepared checkout. JSON Schema validation does not decode the illustrative truncated JPEG.

The local checkout has no built plugin and lacks C++ Protobuf/gRPC development dependencies. No dependencies or simulation assets were downloaded. A C++ build, adapter CTests, freshly built EOS admission, real service failure/Stop replay and selected-service IsOS package qualification remain unverified for these exact source commits. Complete those checks using the existing procedures before claiming runtime compatibility or release qualification.

Run the [SDK compatibility check](package.md#use-the-five-sdk-parts-from-the-wrapper) against the selected IsOS checkout and freshly built owner binaries. Additional wrapper checks from this repository root are:

```sh
python3 tests/check_sdk.py --isos-root /absolute/path/to/isos-p
python3 tests/robot_graph.py --isos-root /absolute/path/to/isos-p
python3 tests/nodes.py
python3 tests/robocasaworker.py
PYTHONPATH=. .local/robocasa-venv/bin/python tests/robotbody.py
ctest --test-dir build -R 'eos-node-plugin' --output-on-failure
python3 tools/check_docs.py --all
```

Local verification on 30 November 2026 passed: three schema/ABI checks (including rejection), four saved-graph preparation checks, twenty declaration tests, sixteen worker tests, twelve stubbed body tests and four native adapter CTests. The compatibility checker passed seven declarations, 21 EOS admission cases and twelve EI-compatible payload descriptors. Logs are under ignored `data/test/five-part-sdk/`. These checks do not replace complete managed RoboCasa package qualification.

## Native node documentation verification, 5 December 2026

The native camera, base, manipulator and gripper references are organized around purpose, inputs/outputs, payload fields, settings and examples. Internal implementation explanations are shortened to references, retaining essential usage limits. The changes describe the existing source 0.2.8 candidate, preserve the RoboCasa references and do not change runtime behavior or publish a package. The camera input uses the shared IsOS schema rather than the private socket envelope; native gripper `opening` retains its existing increasing-toward-closed driver percentage.

Verification commands were `python3 tools/check_docs.py --all`, `python3 tests/fixtures/strict_socket/check.py`, `python3 tests/fixtures/strict_stop_lane/check.py`, `python3 tests/catalogtest.py`, `python3 tests/nodes.py`, `python3 tests/release.py`, `python3 tests/config_modes.py`, `python3 tests/build_env.py` and `git diff --check`; all passed. Complete commands and output are under ignored `data/test/20261205-native-node-docs/`. The saved `check_examples.py` additionally parses all 16 JSON examples in the four EN/CN pairs, compares translated examples, checks native profile bindings/budgets, and checks the relevant schema types, required fields, enums, bounds and additional-field rules against the local IsOS `contract/schemas/node/` definitions. Run `python3 data/test/20261205-native-node-docs/check_examples.py` in this prepared checkout to reproduce that supplemental check. Python `jsonschema` is unavailable here, so the saved helper performs targeted keyword checks, not a full JSON Schema implementation. It does not decode the truncated illustrative JPEG. No C++ build, CTest, live EOS admission or IsOS package qualification was rerun.
