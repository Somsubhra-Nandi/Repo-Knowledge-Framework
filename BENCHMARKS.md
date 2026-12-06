# Benchmarks

Measured on 2026-12-06. Every number in the README comes from this file. Each section
gives the exact commands, so you can rerun it and check the numbers.

## Setup

| | |
|---|---|
| Machine | Apple M4, 10 cores, 24 GB RAM, macOS (Darwin 25.6) |
| Python | 3.13.15 |
| Neo4j | 5.26.34 (`neo4j:5` Docker image from `docker-compose.yml`) |
| Python packages | `mcp` 1.30.0, `neo4j` 6.4.1, `tiktoken` 0.14.0 |
| Tokenizer | `tiktoken` `cl100k_base`. **This is OpenAI's tokenizer, so token counts for Claude are approximate.** |

Repositories (shallow clones into `.bench/repos/`, which git ignores):

| Name | Repo | Commit |
|---|---|---|
| fixture | `tests/fixtures/fullstack_app` (this repo) | this branch |
| fastapi-template | `fastapi/full-stack-fastapi-template` | `a79cf1cd4c4b3884b24a9361844726736ae423fb` |
| flask | `pallets/flask` | `49943b5a94413a530761350f04e896f76e8d620e` |
| django | `django/django` | `6627fe5101667a292bc47f62f37edc49eb593207` |

```bash
docker compose up -d neo4j
python -m venv .venv && .venv/bin/pip install -e ".[core,test]" tiktoken

mkdir -p .bench/repos .bench/results && cd .bench/repos
git clone https://github.com/fastapi/full-stack-fastapi-template.git && git -C full-stack-fastapi-template checkout a79cf1cd4c4b3884b24a9361844726736ae423fb
git clone https://github.com/pallets/flask.git && git -C flask checkout 49943b5a94413a530761350f04e896f76e8d620e
git clone https://github.com/django/django.git && git -C django checkout 6627fe5101667a292bc47f62f37edc49eb593207
cd ../..

graphrag ingest tests/fixtures/fullstack_app --repo-id bench_fixture
graphrag ingest .bench/repos/full-stack-fastapi-template --repo-id bench_fastapi_tpl
graphrag ingest .bench/repos/flask --repo-id bench_flask
```

---

## 1. Tokens: graph answer vs. opening the files

```bash
python scripts/benchmark_tokens.py --json .bench/results/benchmark_tokens.json \
    --dump .bench/results/graph_outputs
```

**Method.** The questions are in `scripts/benchmark_questions.py`: 8 for the fixture and 10
for each real repo. They cover "who calls X", "what breaks if I change Y", "which backend
handler serves this request", "what does X call", "list the endpoints" and "what touches
package Z". For each question:

- **Graph** is the text returned by the MCP tool calls that answer the question. The script
  gets it through FastMCP's own `call_tool`, so the count covers exactly the JSON an agent
  receives (indented with `indent=2`). Every call passes the repo's `repo_id`.
- **Baseline** is the full contents of the files a developer would open to answer the same
  question: the file that defines the subject, plus every file that contains a function in
  the correct answer. It is not the whole repo. The correct answer was worked out from the
  source code (AST walk and grep), never from the graph.
- **Reduction** = 1 − graph / baseline. A negative value means the graph output was larger.
- **Graph answer** is a manual check of the graph output against the correct answer,
  recorded in `benchmark_questions.py`. The script does not compute it. A token saving on
  a wrong or empty answer is not a real saving, so read the two columns together.

### Summary

| Repo | Questions | Graph answer correct / partial / wrong | Reduction, all questions: median (range) | Reduction, correct answers only: median (range) |
|---|---:|---|---|---|
| fixture (4 files) | 8 | 6 / 2 / 0 | −109.8% (−1090.8% to 51.5%) | −215.8% (−1090.8% to 29.0%) |
| fastapi-template | 10 | 3 / 6 / 1 | 80.5% (10.2% to 96.4%) | 77.4% (52.9% to 83.5%) |
| flask | 10 | 4 / 3 / 3 | 94.5% (52.9% to 100.0%) | 94.2% (52.9% to 97.2%) |
| **all** | **28** | **13 / 11 / 4** | | |

How to read this:

- On the 4-file fixture, the graph output is usually **larger** than the files themselves.
  The files are tiny (about 150–350 tokens each), while every FQN and file path in the graph
  output carries the full absolute checkout path. `trace_network_boundary` also repeats the
  same chain once for each RouteCall on that path.
- On the two real repos, the graph output was 53–97% smaller whenever the answer was
  correct. Some of the largest "reductions" (FL6, FL10, T1) are empty or wrong answers, so
  they don't count as savings.
- 37% of all graph-output tokens in this run are the absolute path prefix (for example
  `.Users.<user>.Desktop.Repo-Knowledge-Framework..bench.repos.flask.`, which is 22 tokens
  and appears in every FQN). Repo-relative FQNs would shrink graph output by roughly that
  much. The numbers above do **not** include that change.

### fixture (`tests/fixtures/fullstack_app`, repo_id `bench_fixture`)

| # | Question | Tool calls | Graph tokens | Baseline tokens (files) | Reduction | Graph answer* |
|---|---|---|---:|---:|---:|---|
| F1 | Which backend handler serves the fetch in fetchAllUsers()? | `trace_network_boundary` | 2,322 | 195 (2) | -1090.8% | correct — right handler; same chain repeated 3x (one per RouteCall on that path) |
| F2 | Which backend handler serves removeUser()'s DELETE request? | `trace_network_boundary` | 1,409 | 328 (2) | -329.6% | correct — right handler; chain repeated |
| F3 | Who calls UserService._query_db? | `find_by_fqn` | 478 | 145 (1) | -229.7% | correct — all 4 callers |
| F4 | What breaks if I change UserService.get_by_id? | `analyze_blast_radius` | 165 | 340 (3) | 51.5% | partial — found main.get_user, missed frontend api.fetchUser |
| F5 | What does the create_user handler call, all the way down? | `trace_execution_flow` | 336 | 292 (2) | -15.1% | correct |
| F6 | List every HTTP endpoint and its handler. | `find_endpoints` | 444 | 147 (1) | -202.0% | correct |
| F7 | What SQL does GET /api/users end up running? | `find_data_lineage` | 343 | 292 (2) | -17.5% | partial — names get_all/_query_db as DB code but not the SQL text |
| F8 | Which frontend code sends DELETE /api/users/{id}? | `analyze_blast_radius` | 233 | 328 (2) | 29.0% | correct — removeUser, plus 2 spurious sources (component body, module_level) |

### fastapi-template (repo_id `bench_fastapi_tpl`)

| # | Question | Tool calls | Graph tokens | Baseline tokens (files) | Reduction | Graph answer* |
|---|---|---|---:|---:|---:|---|
| T1 | Which backend handler serves the login request sent from useAuth (LoginService.loginAccessToken)? | `trace_network_boundary`, `find_endpoints` | 160 | 4,446 (3) | 96.4% | partial — 0 stitched chains; handler only found by a 2nd keyword search, path lacks /api/v1 |
| T2 | Which backend handler serves the items page's list fetch (ItemsService.readItems)? | `trace_network_boundary`, `find_endpoints` | 614 | 4,466 (3) | 86.3% | partial — 0 stitched chains; items endpoints listed with prefix lost (GET /) |
| T3 | Which backend handler serves the DeleteUser component's request (UsersService.deleteUser)? | `trace_network_boundary`, `find_endpoints` | 274 | 5,287 (3) | 94.8% | partial — 0 stitched chains; keyword search needed the backend handler name |
| T4 | Who calls crud.create_user? | `find_by_fqn` | 2,358 | 9,230 (7) | 74.5% | partial — 20 of 24 callers; truncated by LIMIT 20 with no truncation flag |
| T5 | What breaks if I change crud.authenticate? | `analyze_blast_radius` | 567 | 2,510 (3) | 77.4% | correct |
| T6 | What breaks if I change core.security.get_password_hash? | `analyze_blast_radius` | 5,749 | 12,195 (14) | 52.9% | correct — 44 callers in the same 13 files as ground truth |
| T7 | Where is deps.get_current_user used? | `find_by_fqn` | 336 | 374 (1) | 10.2% | wrong — reports no callers; Depends(get_current_user) usage is invisible |
| T8 | Who calls utils.send_email? | `find_by_fqn` | 566 | 3,427 (4) | 83.5% | correct |
| T9 | Which frontend code calls UsersService.readUserMe? | `find_by_fqn` | 321 | 4,078 (3) | 92.1% | partial — found useAuth, missed admin.tsx beforeLoad arrow function |
| T10 | List every backend API endpoint and its handler. | `find_endpoints` | 2,123 | 3,511 (5) | 39.5% | partial — 18 of 23 routes, all without router prefixes; '/' routes collide |

### flask (repo_id `bench_flask`)

| # | Question | Tool calls | Graph tokens | Baseline tokens (files) | Reduction | Graph answer* |
|---|---|---|---:|---:|---:|---|
| FL1 | Who calls get_db() in the flaskr tutorial? | `find_by_fqn` | 1,588 | 3,373 (7) | 52.9% | correct — all 9 app callers + 7 test callers |
| FL2 | What breaks if I change Flask.handle_user_exception? | `analyze_blast_radius` | 402 | 14,304 (1) | 97.2% | correct |
| FL3 | Who calls the Flask.make_response app method? | `find_by_fqn` | 1,250 | 19,975 (2) | 93.7% | partial — 1 of 2 real callers + 6 false positives (tests calling the helper) |
| FL4 | What does Flask.full_dispatch_request call directly? | `find_by_fqn` | 671 | 14,304 (1) | 95.3% | correct |
| FL5 | What breaks if I change helpers._split_blueprint_path? | `analyze_blast_radius` | 11,295 | 61,497 (14) | 81.6% | partial — right files, some false positives; hit the 100-row cap |
| FL6 | Which endpoints does the flaskr tutorial expose, and which function handles each? | `find_endpoints` | 24 | 1,473 (2) | 98.4% | wrong — 0 endpoints: route regex needs methods=[...], flaskr uses tuples/no methods |
| FL7 | Who calls helpers.send_file? | `find_by_fqn` | 565 | 8,163 (2) | 93.1% | correct |
| FL8 | What breaks if I change Flask.get_send_file_max_age? | `analyze_blast_radius` | 625 | 16,796 (2) | 96.3% | partial — right, plus 1 false positive (blueprint test) |
| FL9 | What calls SecureCookieSessionInterface.save_session? | `find_by_fqn` | 1,260 | 19,872 (3) | 93.7% | wrong — 0 of 2 callers (calls go through self.session_interface) |
| FL10 | Which methods touch werkzeug? | `map_third_party_deps` | 40 | 98,825 (26) | 100.0% | wrong — 0 results: ingest stores no Package nodes (import-prefix bug) |

\* Manual check against the correct answer, which was worked out from the source code. See `truth` and `verdict` in `scripts/benchmark_questions.py`.

---

## 2. Parse health

```bash
python scripts/parse_health.py tests/fixtures/fullstack_app .bench/repos/full-stack-fastapi-template \
    .bench/repos/flask .bench/repos/django --json .bench/results/parse_health.json
```

The script counts the files that the ingestion walker (`RepoWalker`) finds, then:

- **Parsed:** files where `parse_file` succeeded.
- **Failed:** files where `parse_file` raised an error.
- **ERROR/MISSING:** files whose Tree-sitter tree contains an `ERROR` or `MISSING` node.

| Repo | Language | Found | Parsed | Failed | Files with ERROR/MISSING nodes |
|---|---|---:|---:|---:|---:|
| fixture | python | 2 | 2 | 0 | 0 |
| fixture | typescript | 2 | 2 | 0 | 0 |
| **fixture** | **all** | **4** | **4** | **0** | **0** |
| fastapi-template | css | 1 | 1 | 0 | 1 |
| fastapi-template | html | 4 | 4 | 0 | 0 |
| fastapi-template | python | 43 | 43 | 0 | 0 |
| fastapi-template | shell | 8 | 8 | 0 | 0 |
| fastapi-template | typescript | 109 | 109 | 0 | 0 |
| **fastapi-template** | **all** | **165** | **165** | **0** | **1** |
| flask | css | 2 | 2 | 0 | 0 |
| flask | html | 20 | 20 | 0 | 3 |
| flask | python | 83 | 83 | 0 | 0 |
| flask | shell | 1 | 1 | 0 | 0 |
| flask | sql | 2 | 2 | 0 | 0 |
| **flask** | **all** | **108** | **108** | **0** | **3** |
| django | css | 44 | 44 | 0 | 11 |
| django | html | 371 | 371 | 0 | 36 |
| django | javascript | 111 | 111 | 0 | 2 |
| django | python | 2943 | 2943 | 0 | 1 |
| django | shell | 2 | 2 | 0 | 0 |
| **django** | **all** | **3471** | **3471** | **0** | **50** |

**No fix was made, so there is no before/after.** Every ERROR/MISSING file was checked, and none of
them comes from a parser problem in this project:

- **`.tsx` is parsed with the TSX grammar.** `load_language` already picks `language_tsx` for
  `.tsx`. In the FastAPI template, 70/70 `.tsx` files and 39/39 `.ts` files parse with no error nodes.
- **HTML (39 files) and Django's `.js` templates (2 files)** contain Jinja/Django template
  syntax (`{% ... %}`, `{{ url_for(...) }}`) inside markup or attributes. These files are
  templates, not plain HTML or JS, so error nodes are expected.
- **CSS (12 files):** 8 Django files have unquoted `url(../img/x.svg)`. This is valid CSS,
  but `tree-sitter-css` 0.25.0 (the latest release) can't parse it. It's an upstream grammar
  limitation. The parsed output is unaffected: `admin/css/base.css` yields 202 selectors both
  as-is and with the URLs quoted. The other CSS errors come from Tailwind's `@custom-variant`
  (1), deliberately malformed test fixtures (3) and select2's vendored CSS (2).
- **Python (1 file):** `tests/test_runner_apps/tagged/tests_syntax_error.py` is broken on purpose.

---

## 3. Call-link accuracy (CALLS edges)

```bash
python scripts/sample_call_edges.py --repo-id bench_flask --repo-root .bench/repos/flask \
    --total 50 --seed 20261206 --json .bench/results/call_edge_sample.json
```

Edges in `bench_flask`: 3,242 in total. By confidence: 1.0: 336, 0.9: 1,263, 0.7: 508,
0.2: 1,135. The script sorts the edges deterministically, then samples them with
`random.Random(20261206)`: 13 at 1.0, 13 at 0.9, 12 at 0.7 and 12 at 0.2. For each edge I opened
the source line it points to and checked where the call really goes.

**How each edge was marked:**

- **correct:** the callee is the function actually called. For edges at 0.7 that point to
  an external package (e.g. `os.path.abspath`), "correct" means the dotted name is the real
  callee.
- **wrong:** the callee is a different function from the one actually called.
- **unclear:** the edge records a raw expression rather than a function, or the call's
  target can't be determined statically.
- **Confidence 0.2 means "unresolved"** (callee `unresolved.<name>`). Here "correct" means
  the call does exist and its target really isn't defined in the repo (a builtin, stdlib or
  third-party function). "Wrong" means it should have linked to a function in the repo.

| Confidence | What it means in the resolver | Correct | Wrong | Unclear | Precision (correct / (correct + wrong)) | 95% Wilson interval |
|---|---|---:|---:|---:|---:|---|
| 1.0 | exact FQN, or one unique suffix match | 13 | 0 | 0 | **100%** (13/13) | 77–100% |
| 0.9 | receiver stripped (`x.f()` → any `*.f`) | 5 | 7 | 1 | **42%** (5/12) | 19–68% |
| 0.7 | several suffix matches, or a module imported by the file | 9 | 2 | 1 | **82%** (9/11) | 52–95% |
| 0.2 | unresolved (checked: should it have stayed unresolved?) | 11 | 1 | 0 | **92%** (11/12) | 65–99% |

Combining the three linked levels (1.0, 0.9 and 0.7) gives 27 correct and 9 wrong (75%).
Weighting each level by its share of edges in the repo gives about 61%. The samples are
small (12–13 per level), so the intervals are wide.

What goes wrong:

- **0.9 is the least reliable level, and the largest (39% of edges).** Stripping the
  receiver links `client.get()` to whatever repo function is called `get` (a test view, an
  `AsyncMethodView.get`), and `click.echo()` to a test helper named `echo`. Confidence does
  **not** go down steadily: 0.9 is less accurate than 0.7.
- **Imports are ignored when several functions share a name.** `Flask(...)` in
  `tests/test_cli.py` is imported from `flask`, but it was linked to a `Flask` class in
  `tests/test_config.py` (E32). The tie-break added in this branch picks the candidate whose
  module is closest to the caller's, and here the closest one is wrong.
- **Decorated methods lose their class in the FQN** (`sansio.app.add_url_rule` instead of
  `App.add_url_rule`). The edges still point to the right function.

### Sample and verdicts

| # | conf | caller (file:line) | source | callee | verdict | note |
|---|---|---|---|---|---|---|
| E01 | 1.0 | `tests/test_user_error_handler.py:127` | `raise ForbiddenSubclassUnregistered()` | `tests.test_user_error_handler.ForbiddenSubclassUnregistered` | correct | class defined in the same test |
| E02 | 1.0 | `examples/tutorial/tests/test_auth.py:19` | `get_db().execute("SELECT * FROM user WHERE username = 'a'").fetchone()` | `examples.tutorial.flaskr.db.get_db` | correct |  |
| E03 | 1.0 | `tests/test_basic.py:1868` | `app.add_url_rule("/", "index", self.index)` | `src.flask.sansio.app.add_url_rule` | correct | App.add_url_rule (inherited by Flask); FQN drops the class |
| E04 | 1.0 | `tests/type_check/typing_route.py:93` | `return stream_template("index.html", name="Hello")` | `src.flask.templating.stream_template` | correct |  |
| E05 | 1.0 | `tests/test_blueprints.py:554` | `app.register_blueprint(bp, url_prefix="/py")` | `src.flask.sansio.app.register_blueprint` | correct | FQN drops the class |
| E06 | 1.0 | `tests/test_templating.py:349` | `app.add_template_test(is_boolean, "boolean")` | `src.flask.sansio.app.add_template_test` | correct | FQN drops the class |
| E07 | 1.0 | `tests/test_blueprints.py:229` | `app.register_blueprint(blueprint)` | `src.flask.sansio.app.register_blueprint` | correct |  |
| E08 | 1.0 | `tests/test_cli.py:513` | `app.add_url_rule("/a", host="a", endpoint="a")` | `src.flask.sansio.app.add_url_rule` | correct |  |
| E09 | 1.0 | `src/flask/wrappers.py:195` | `return _split_blueprint_path(name)` | `src.flask.helpers._split_blueprint_path` | correct |  |
| E10 | 1.0 | `examples/tutorial/flaskr/auth.py:109` | `return render_template("auth/login.html")` | `src.flask.templating.render_template` | correct |  |
| E11 | 1.0 | `tests/test_helpers.py:66` | `with app.send_static_file(FakePath("index.html")) as rv:` | `tests.test_helpers.FakePath` | correct | constructor of test-local class |
| E12 | 1.0 | `tests/test_views.py:95` | `app.add_url_rule("/", view_func=Index.as_view("index"))` | `src.flask.sansio.app.add_url_rule` | correct |  |
| E13 | 1.0 | `tests/test_blueprints.py:692` | `return template_string()` | `tests.test_blueprints.template_string` | correct | nested fn in same test |
| E14 | 0.9 | `src/flask/cli.py:398` | `ctx.with_resource(app.app_context())` | `src.flask.app.Flask.app_context` | correct |  |
| E15 | 0.9 | `tests/test_json.py:141` | `r = client.get()` | `tests.test_async.AsyncMethodView.get` | wrong | client.get is the test client, not AsyncMethodView.get |
| E16 | 0.9 | `tests/test_signals.py:30` | `return flask.render_template("simple_template.html", whiskey=42)` | `src.flask.templating.render_template` | correct |  |
| E17 | 0.9 | `tests/test_blueprints.py:825` | `resp = client.get("/").data` | `tests.test_async.AsyncMethodView.get` | wrong | client.get -> AsyncMethodView.get |
| E18 | 0.9 | `src/flask/templating.py:195` | `ctx = app_ctx._get_current_object()` | `src.flask.globals.ProxyMixin._get_current_object` | unclear | runtime target is werkzeug LocalProxy; edge points to the typing stub |
| E19 | 0.9 | `tests/test_cli.py:357` | `click.echo(current_app.name)` | `tests.test_testing.echo` | wrong | click.echo -> a test helper named echo |
| E20 | 0.9 | `tests/test_signals.py:108` | `assert app.test_client().get("/").status_code == 500` | `src.flask.app.Flask.test_client` | correct |  |
| E21 | 0.9 | `tests/test_blueprints.py:506` | `rv = client.get("/")` | `tests.test_async.AsyncMethodView.get` | wrong | client.get -> AsyncMethodView.get |
| E22 | 0.9 | `tests/test_cli.py:326` | `click.echo(current_app.name)` | `tests.test_testing.echo` | wrong | click.echo -> a test helper named echo |
| E23 | 0.9 | `tests/test_basic.py:944` | `resp = client.get("/")` | `tests.test_basic.get` | wrong | client.get -> a view fn named get in another test |
| E24 | 0.9 | `tests/test_basic.py:931` | `@app.errorhandler(500)` | `src.flask.sansio.scaffold.errorhandler` | correct | decorator call |
| E25 | 0.9 | `tests/test_appctx.py:39` | `with app.app_context():` | `src.flask.app.Flask.app_context` | correct |  |
| E26 | 0.9 | `src/flask/ctx.py:193` | `original = _cv_app.get(None)` | `src.flask.ctx._AppCtxGlobals.get` | wrong | ContextVar.get -> _AppCtxGlobals.get |
| E27 | 0.7 | `tests/test_config.py:34` | `current_dir = os.path.dirname(os.path.abspath(__file__))` | `os.path.abspath` | correct | external, named correctly |
| E28 | 0.7 | `src/flask/json/tag.py:327` | `return self._untag_scan(loads(value))` | `src.flask.json.tag.TaggedJSONSerializer.loads` | wrong | imported json loads -> self-loop to TaggedJSONSerializer.loads |
| E29 | 0.7 | `src/flask/cli.py:806` | `value = click.STRING(value, param, ctx).lower()  # type: ignore[union-` | `click.STRING(value, param, ctx).lower` | unclear | raw expression recorded, not a function |
| E30 | 0.7 | `tests/test_appctx.py:28` | `with pytest.raises(RuntimeError):` | `pytest.raises` | correct |  |
| E31 | 0.7 | `tests/test_cli.py:624` | `with pytest.raises(click.BadParameter):` | `pytest.raises` | correct |  |
| E32 | 0.7 | `tests/test_cli.py:349` | `return Flask("flaskgroup")` | `tests.test_config.Flask` | wrong | Flask() imported from flask -> a Flask class in tests/test_config.py |
| E33 | 0.7 | `tests/conftest.py:93` | `monkeypatch.setattr(sys, "prefix", os.fspath(modules_tmp_path))` | `os.fspath` | correct |  |
| E34 | 0.7 | `tests/test_blueprints.py:937` | `flask.g.setdefault("seen", []).append("parent_1")` | `flask.g.setdefault` | correct | named correctly but not linked to ctx._AppCtxGlobals.setdefault |
| E35 | 0.7 | `docs/conf.py:83` | `if packaging.version.parse(release).is_devrelease:` | `packaging.version.parse` | correct |  |
| E36 | 0.7 | `tests/test_basic.py:473` | `the_uuid = uuid.uuid4()` | `uuid.uuid4` | correct |  |
| E37 | 0.7 | `tests/test_user_error_handler.py:19` | `with pytest.raises(TypeError) as exc_info:` | `pytest.raises` | correct |  |
| E38 | 0.7 | `examples/tutorial/flaskr/__init__.py:8` | `app = Flask(__name__, instance_relative_config=True)` | `src.flask.app.Flask` | correct |  |
| E39 | 0.2 | `src/flask/sansio/blueprints.py:690` | `lambda s: s.app.url_default_functions.setdefault(None, []).append(f)` | `unresolved.s.app.url_default_functions.setdefault(None, []).append` | correct | builtin list method |
| E40 | 0.2 | `src/flask/json/tag.py:141` | `return [self.serializer.tag(item) for item in value]` | `unresolved.self.serializer.tag` | wrong | should resolve to TaggedJSONSerializer.tag |
| E41 | 0.2 | `src/flask/testing.py:61` | `) != bool(subdomain or url_scheme), (` | `unresolved.bool` | correct | builtin |
| E42 | 0.2 | `tests/test_templating.py:68` | `assert rv.data.split() == [b"42", b"23", b"False", b"aha"]` | `unresolved.rv.data.split` | correct | bytes method |
| E43 | 0.2 | `tests/test_templating.py:97` | `"non_escaping_template.txt", text=text, html=Markup(text)` | `unresolved.Markup` | correct | markupsafe |
| E44 | 0.2 | `tests/test_templating.py:120` | `assert macro("World") == "Hello World!"` | `unresolved.macro` | correct | runtime Jinja macro |
| E45 | 0.2 | `tests/test_user_error_handler.py:145` | `raise InternalServerError()` | `unresolved.InternalServerError` | correct | werkzeug |
| E46 | 0.2 | `src/flask/sansio/app.py:877` | `exc_class, code = self._get_exc_class_and_code(type(e))` | `unresolved.type` | correct | builtin |
| E47 | 0.2 | `tests/conftest.py:56` | `monkeypatch.syspath_prepend(os.path.join(os.path.dirname(__file__), "t` | `unresolved.monkeypatch.syspath_prepend` | correct | pytest |
| E48 | 0.2 | `tests/test_testing.py:61` | `flask.g.user_agent = str(flask.request.user_agent)` | `unresolved.str` | correct | builtin |
| E49 | 0.2 | `src/flask/blueprints.py:78` | `return int(value.total_seconds())` | `unresolved.int` | correct | builtin |
| E50 | 0.2 | `tests/test_logging.py:57` | `app.logger.error("test")` | `unresolved.app.logger.error` | correct | logging |

---

## 4. Size test (1,000+ files)

Repo: [django/django](https://github.com/django/django) at commit `6627fe5101667a292bc47f62f37edc49eb593207`,
ingested into an empty `bench_django` namespace on an Apple M4 (10 cores, 24 GB RAM) with Neo4j 5.26 in Docker.
Nothing else was using the machine or the database during either run. Timings are `/usr/bin/time -p` wall clock.

| Run | Files found | Parsed | Skipped (unchanged) | Failed | Wall time | Time per file |
|---|---|---|---|---|---|---|
| 1 (empty namespace) | 3,471 | 3,471 | 0 | 0 | 6,336 s (1 h 46 min) | 1.83 s |
| 2 (no changes) | 3,471 | 0 | 3,471 | 0 | 14.8 s | 0.004 s |

Run 1 wrote 64,696 nodes and 129,995 CALLS edges. Almost all of the time is the write phase: a Tree-sitter
parse of the same 3,471 files on its own (`scripts/parse_health.py .bench/repos/django`) takes 4.6 s. Of the
6,336 s wall time, 2,364 s was CPU in the ingest process (call resolution and building the write
queries) and the rest was waiting, mostly on Neo4j, which receives the writes one file at a time. A first
ingest of a repo this size is a batch job, not an interactive one. Re-running on unchanged code is fast
because each file's SHA-256 is compared with the stored hash before anything is parsed.

Reproduce:

```bash
git clone https://github.com/django/django .bench/repos/django
git -C .bench/repos/django checkout 6627fe5101667a292bc47f62f37edc49eb593207
/usr/bin/time -p graphrag ingest .bench/repos/django --repo-id bench_django --quiet   # run 1
/usr/bin/time -p graphrag ingest .bench/repos/django --repo-id bench_django --quiet   # run 2
```

---

## Bugs found while measuring (not fixed in this branch)

These bugs affect the numbers above. They are recorded here, not fixed, so the
measurements describe the code as it is now.

1. **No `Package` nodes are ever written** (`Neo4jWriter._write_imports`). Module names come
   from absolute paths, so they start with `.`. That makes the "internal" prefix
   `module_name.split(".")[0]` equal to `""`, which matches every import. As a result every
   import, including `werkzeug` and `os`, becomes a placeholder `File` node.
   `map_third_party_deps` and `estimate_migration_cost` therefore always return nothing (FL10).
2. **Internal `IMPORTS` edges point to placeholder files.** Their paths are relative (e.g.
   `utils.py`) and never match the real absolute-path `File` nodes, which affects
   `find_circular_dependencies` and the module diagrams.
3. **The Flask route regex only matches `methods=[...]`.** It misses routes written with
   tuples or with no `methods` at all, so none of the flaskr tutorial's 7 routes are found (FL6).
4. **FastAPI router prefixes are dropped** (`APIRouter(prefix=...)`, `include_router(prefix=...)`).
   Endpoints are keyed by `(path, method)`, so for example `GET /` from items and users collide (T10).
5. **No RouteCalls are found for generated API clients** (`client.get({url: '/api/v1/...'})`), so
   cross-language stitching found 0 links in the FastAPI template (T1–T3).
6. **Results are cut off without saying so:** `find_by_fqn` returns at most 20 callers (T4).
   `analyze_blast_radius` returns at most 100 rows, and the same caller can appear once for
   each depth (FL5).
7. **The test suite deletes data it didn't create.** Several integration tests clean up
   with path-substring matches and no `repo_id` scope. For example, `test_stitch_integration`
   deletes anything containing `fullstack_app`, and `test_endpoint_ingestion` deletes anything
   whose path contains `/users`. During this run, `pytest` wiped the `bench_fixture` namespace
   and some FastAPI-template endpoints. I deleted both namespaces, ingested them again, and
   reran the benchmark: the output matched the original run exactly. Don't run the tests
   against a Neo4j instance that holds data you care about.
8. **`mcp>=1.0.0` installed mcp 2.x**, which removed `mcp.server.fastmcp`. The server then fell
   back to its stub and could not run. **Fixed in this branch** by pinning `mcp[cli]>=1.0.0,<2`.
