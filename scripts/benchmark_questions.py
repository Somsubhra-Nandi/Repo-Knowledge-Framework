"""
Questions for scripts/benchmark_tokens.py.

Each question lists:
  calls          - the MCP tool calls an agent would make to answer it (tool name, kwargs).
                   FQNs are written as "@path/to/file.py::Name.method" and expanded to the
                   absolute-path FQN the ingester produces for the checked-out repo.
  baseline_files - files a developer would open instead: the file defining the subject plus
                   every file containing a function in the ground-truth answer. Ground truth
                   was taken from the source (AST/grep), not from the graph.
  truth          - short statement of the ground-truth answer, for reviewing graph output.
  verdict        - (correct | partial | wrong, note): MANUAL review of the graph output
                   against `truth` for the commits below. Not computed by the script.

Repo commits used for BENCHMARKS.md:
  full-stack-fastapi-template  a79cf1cd4c4b3884b24a9361844726736ae423fb
  flask                        49943b5a94413a530761350f04e896f76e8d620e
"""

FIXTURE = [
    {
        "id": "F1",
        "question": "Which backend handler serves the fetch in fetchAllUsers()?",
        "calls": [("trace_network_boundary", {"path_or_method": "fetchAllUsers"})],
        "baseline_files": ["frontend/api.ts", "backend/main.py"],
        "truth": "GET /api/users -> backend/main.py get_users",
        "verdict": ('correct', 'right handler; same chain repeated 3x (one per RouteCall on that path)'),
    },
    {
        "id": "F2",
        "question": "Which backend handler serves removeUser()'s DELETE request?",
        "calls": [("trace_network_boundary", {"path_or_method": "removeUser"})],
        "baseline_files": ["frontend/UserComponent.tsx", "backend/main.py"],
        "truth": "DELETE /api/users/{user_id} -> backend/main.py delete_user",
        "verdict": ('correct', 'right handler; chain repeated'),
    },
    {
        "id": "F3",
        "question": "Who calls UserService._query_db?",
        "calls": [("find_by_fqn", {"fqn": "@backend/users.py::UserService._query_db"})],
        "baseline_files": ["backend/users.py"],
        "truth": "UserService.get_all, create, get_by_id, delete",
        "verdict": ('correct', 'all 4 callers'),
    },
    {
        "id": "F4",
        "question": "What breaks if I change UserService.get_by_id?",
        "calls": [("analyze_blast_radius", {"fqn": "@backend/users.py::UserService.get_by_id"})],
        "baseline_files": ["backend/users.py", "backend/main.py", "frontend/api.ts"],
        "truth": "main.get_user (GET /api/users/{user_id}) and frontend api.fetchUser",
        "verdict": ('partial', 'found main.get_user, missed frontend api.fetchUser'),
    },
    {
        "id": "F5",
        "question": "What does the create_user handler call, all the way down?",
        "calls": [("trace_execution_flow", {"fqn": "@backend/main.py::create_user"})],
        "baseline_files": ["backend/main.py", "backend/users.py"],
        "truth": "UserService(), UserService.create -> UserService._query_db",
        "verdict": ('correct', ''),
    },
    {
        "id": "F6",
        "question": "List every HTTP endpoint and its handler.",
        "calls": [("find_endpoints", {"keyword": ""})],
        "baseline_files": ["backend/main.py"],
        "truth": "GET/POST /api/users, GET/DELETE /api/users/{user_id} in backend/main.py",
        "verdict": ('correct', ''),
    },
    {
        "id": "F7",
        "question": "What SQL does GET /api/users end up running?",
        "calls": [("find_data_lineage", {"method_fqn": "@backend/main.py::get_users"})],
        "baseline_files": ["backend/main.py", "backend/users.py"],
        "truth": "get_users -> UserService.get_all -> _query_db('SELECT * FROM users')",
        "verdict": ('partial', 'names get_all/_query_db as DB code but not the SQL text'),
    },
    {
        "id": "F8",
        "question": "Which frontend code sends DELETE /api/users/{id}?",
        "calls": [("analyze_blast_radius", {"fqn": "@backend/main.py::delete_user"})],
        "baseline_files": ["backend/main.py", "frontend/UserComponent.tsx"],
        "truth": "UserComponent.removeUser",
        "verdict": ('correct', 'removeUser, plus 2 spurious sources (component body, module_level)'),
    },
]

FASTAPI_TEMPLATE = [
    {
        "id": "T1",
        "question": "Which backend handler serves the login request sent from useAuth "
        "(LoginService.loginAccessToken)?",
        "calls": [
            ("trace_network_boundary", {"path_or_method": "/login/access-token"}),
            ("find_endpoints", {"keyword": "access-token"}),
        ],
        "baseline_files": [
            "frontend/src/hooks/useAuth.ts",
            "frontend/src/client/sdk.gen.ts",
            "backend/app/api/routes/login.py",
        ],
        "truth": "POST /api/v1/login/access-token -> routes/login.py login_access_token",
        "verdict": ('partial', '0 stitched chains; handler only found by a 2nd keyword search, path lacks /api/v1'),
    },
    {
        "id": "T2",
        "question": "Which backend handler serves the items page's list fetch "
        "(ItemsService.readItems)?",
        "calls": [
            ("trace_network_boundary", {"path_or_method": "/items"}),
            ("find_endpoints", {"keyword": "items"}),
        ],
        "baseline_files": [
            "frontend/src/routes/_layout/items.tsx",
            "frontend/src/client/sdk.gen.ts",
            "backend/app/api/routes/items.py",
        ],
        "truth": "GET /api/v1/items/ -> routes/items.py read_items",
        "verdict": ('partial', '0 stitched chains; items endpoints listed with prefix lost (GET /)'),
    },
    {
        "id": "T3",
        "question": "Which backend handler serves the DeleteUser component's request "
        "(UsersService.deleteUser)?",
        "calls": [
            ("trace_network_boundary", {"path_or_method": "deleteUser"}),
            ("find_endpoints", {"keyword": "delete_user"}),
        ],
        "baseline_files": [
            "frontend/src/components/Admin/DeleteUser.tsx",
            "frontend/src/client/sdk.gen.ts",
            "backend/app/api/routes/users.py",
        ],
        "truth": "DELETE /api/v1/users/{user_id} -> routes/users.py delete_user",
        "verdict": ('partial', '0 stitched chains; keyword search needed the backend handler name'),
    },
    {
        "id": "T4",
        "question": "Who calls crud.create_user?",
        "calls": [("find_by_fqn", {"fqn": "@backend/app/crud.py::create_user"})],
        "baseline_files": [
            "backend/app/crud.py",
            "backend/app/api/routes/users.py",
            "backend/app/core/db.py",
            "backend/tests/api/routes/test_login.py",
            "backend/tests/api/routes/test_users.py",
            "backend/tests/crud/test_user.py",
            "backend/tests/utils/user.py",
        ],
        "truth": "routes/users.py create_user + register_user, core/db.py init_db, "
        "tests/utils/user.py (2 fns), 20 test functions in 3 test files",
        "verdict": ('partial', '20 of 24 callers; truncated by LIMIT 20 with no truncation flag'),
    },
    {
        "id": "T5",
        "question": "What breaks if I change crud.authenticate?",
        "calls": [("analyze_blast_radius", {"fqn": "@backend/app/crud.py::authenticate"})],
        "baseline_files": [
            "backend/app/crud.py",
            "backend/app/api/routes/login.py",
            "backend/tests/crud/test_user.py",
        ],
        "truth": "routes/login.py login_access_token; 3 tests in tests/crud/test_user.py",
        "verdict": ('correct', ''),
    },
    {
        "id": "T6",
        "question": "What breaks if I change core.security.get_password_hash?",
        "calls": [
            (
                "analyze_blast_radius",
                {"fqn": "@backend/app/core/security.py::get_password_hash"},
            )
        ],
        "baseline_files": [
            "backend/app/core/security.py",
            "backend/app/api/routes/login.py",
            "backend/app/api/routes/private.py",
            "backend/app/api/routes/users.py",
            "backend/app/core/db.py",
            "backend/app/crud.py",
            "backend/app/initial_data.py",
            "backend/tests/api/routes/test_items.py",
            "backend/tests/api/routes/test_login.py",
            "backend/tests/api/routes/test_users.py",
            "backend/tests/conftest.py",
            "backend/tests/crud/test_user.py",
            "backend/tests/utils/item.py",
            "backend/tests/utils/user.py",
        ],
        "truth": "direct: crud.create_user, crud.update_user, private.create_user, "
        "users.update_password_me; transitively route handlers, init_db/initial_data, "
        "test helpers and ~30 tests",
        "verdict": ('correct', '44 callers in the same 13 files as ground truth'),
    },
    {
        "id": "T7",
        "question": "Where is deps.get_current_user used?",
        "calls": [("find_by_fqn", {"fqn": "@backend/app/api/deps.py::get_current_user"})],
        "baseline_files": ["backend/app/api/deps.py"],
        "truth": "Not called directly: wired via Depends(get_current_user) in the "
        "CurrentUser alias in deps.py",
        "verdict": ('wrong', 'reports no callers; Depends(get_current_user) usage is invisible'),
    },
    {
        "id": "T8",
        "question": "Who calls utils.send_email?",
        "calls": [("find_by_fqn", {"fqn": "@backend/app/utils.py::send_email"})],
        "baseline_files": [
            "backend/app/utils.py",
            "backend/app/api/routes/login.py",
            "backend/app/api/routes/users.py",
            "backend/app/api/routes/utils.py",
        ],
        "truth": "login.recover_password, users.create_user, routes/utils.test_email",
        "verdict": ('correct', ''),
    },
    {
        "id": "T9",
        "question": "Which frontend code calls UsersService.readUserMe?",
        "calls": [
            (
                "find_by_fqn",
                {"fqn": "@frontend/src/client/sdk.gen.ts::UsersService.readUserMe"},
            )
        ],
        "baseline_files": [
            "frontend/src/client/sdk.gen.ts",
            "frontend/src/hooks/useAuth.ts",
            "frontend/src/routes/_layout/admin.tsx",
        ],
        "truth": "hooks/useAuth.ts (useQuery queryFn), routes/_layout/admin.tsx (beforeLoad)",
        "verdict": ('partial', 'found useAuth, missed admin.tsx beforeLoad arrow function'),
    },
    {
        "id": "T10",
        "question": "List every backend API endpoint and its handler.",
        "calls": [("find_endpoints", {"keyword": ""})],
        "baseline_files": [
            "backend/app/api/routes/items.py",
            "backend/app/api/routes/login.py",
            "backend/app/api/routes/private.py",
            "backend/app/api/routes/users.py",
            "backend/app/api/routes/utils.py",
        ],
        "truth": "23 routes under /api/v1 across 5 router files (prefixes /items, /users, "
        "/utils, /private, none for login)",
        "verdict": ('partial', "18 of 23 routes, all without router prefixes; '/' routes collide"),
    },
]

FLASK = [
    {
        "id": "FL1",
        "question": "Who calls get_db() in the flaskr tutorial?",
        "calls": [("find_by_fqn", {"fqn": "@examples/tutorial/flaskr/db.py::get_db"})],
        "baseline_files": [
            "examples/tutorial/flaskr/db.py",
            "examples/tutorial/flaskr/auth.py",
            "examples/tutorial/flaskr/blog.py",
            "examples/tutorial/tests/conftest.py",
            "examples/tutorial/tests/test_auth.py",
            "examples/tutorial/tests/test_blog.py",
            "examples/tutorial/tests/test_db.py",
        ],
        "truth": "auth: load_logged_in_user, register, login; blog: index, get_post, create, "
        "update, delete; db.init_db; plus tests",
        "verdict": ('correct', 'all 9 app callers + 7 test callers'),
    },
    {
        "id": "FL2",
        "question": "What breaks if I change Flask.handle_user_exception?",
        "calls": [
            (
                "analyze_blast_radius",
                {"fqn": "@src/flask/app.py::Flask.handle_user_exception"},
            )
        ],
        "baseline_files": ["src/flask/app.py"],
        "truth": "Flask.full_dispatch_request -> Flask.wsgi_app -> Flask.__call__",
        "verdict": ('correct', ''),
    },
    {
        "id": "FL3",
        "question": "Who calls the Flask.make_response app method?",
        "calls": [("find_by_fqn", {"fqn": "@src/flask/app.py::Flask.make_response"})],
        "baseline_files": ["src/flask/app.py", "src/flask/helpers.py"],
        "truth": "Flask.finalize_request; helpers.make_response (via current_app)",
        "verdict": ('partial', '1 of 2 real callers + 6 false positives (tests calling the helper)'),
    },
    {
        "id": "FL4",
        "question": "What does Flask.full_dispatch_request call directly?",
        "calls": [("find_by_fqn", {"fqn": "@src/flask/app.py::Flask.full_dispatch_request"})],
        "baseline_files": ["src/flask/app.py"],
        "truth": "preprocess_request, dispatch_request, handle_user_exception, "
        "finalize_request (+ warnings.warn, request_started.send)",
        "verdict": ('correct', ''),
    },
    {
        "id": "FL5",
        "question": "What breaks if I change helpers._split_blueprint_path?",
        "calls": [
            (
                "analyze_blast_radius",
                {"fqn": "@src/flask/helpers.py::_split_blueprint_path"},
            )
        ],
        "baseline_files": [
            "src/flask/helpers.py",
            "src/flask/wrappers.py",
            "src/flask/sansio/app.py",
            "src/flask/app.py",
            "examples/tutorial/flaskr/auth.py",
            "examples/tutorial/flaskr/blog.py",
            "tests/test_appctx.py",
            "tests/test_basic.py",
            "tests/test_blueprints.py",
            "tests/test_converters.py",
            "tests/test_helpers.py",
            "tests/test_regression.py",
            "tests/test_reqctx.py",
            "tests/test_testing.py",
        ],
        "truth": "itself (recursive), Request.blueprints, App.inject_url_defaults -> "
        "Flask.url_for -> helpers.url_for -> flaskr views and ~40 tests",
        "verdict": ('partial', 'right files, some false positives; hit the 100-row cap'),
    },
    {
        "id": "FL6",
        "question": "Which endpoints does the flaskr tutorial expose, and which function "
        "handles each?",
        "calls": [("find_endpoints", {"keyword": "flaskr"})],
        "baseline_files": [
            "examples/tutorial/flaskr/auth.py",
            "examples/tutorial/flaskr/blog.py",
        ],
        "truth": "/auth/register, /auth/login, /auth/logout, /, /create, /<int:id>/update, "
        "/<int:id>/delete",
        "verdict": ('wrong', '0 endpoints: route regex needs methods=[...], flaskr uses tuples/no methods'),
    },
    {
        "id": "FL7",
        "question": "Who calls helpers.send_file?",
        "calls": [("find_by_fqn", {"fqn": "@src/flask/helpers.py::send_file"})],
        "baseline_files": ["src/flask/helpers.py", "tests/test_helpers.py"],
        "truth": "TestSendfile tests in tests/test_helpers.py only",
        "verdict": ('correct', ''),
    },
    {
        "id": "FL8",
        "question": "What breaks if I change Flask.get_send_file_max_age?",
        "calls": [
            (
                "analyze_blast_radius",
                {"fqn": "@src/flask/app.py::Flask.get_send_file_max_age"},
            )
        ],
        "baseline_files": ["src/flask/app.py", "tests/test_helpers.py"],
        "truth": "Flask.send_static_file (not Blueprint's, which has its own); "
        "TestSendfile.test_static_file",
        "verdict": ('partial', 'right, plus 1 false positive (blueprint test)'),
    },
    {
        "id": "FL9",
        "question": "What calls SecureCookieSessionInterface.save_session?",
        "calls": [
            (
                "find_by_fqn",
                {"fqn": "@src/flask/sessions.py::SecureCookieSessionInterface.save_session"},
            )
        ],
        "baseline_files": [
            "src/flask/sessions.py",
            "src/flask/app.py",
            "src/flask/testing.py",
        ],
        "truth": "Flask.process_response, FlaskClient.session_transaction "
        "(both via .session_interface.save_session)",
        "verdict": ('wrong', '0 of 2 callers (calls go through self.session_interface)'),
    },
    {
        "id": "FL10",
        "question": "Which methods touch werkzeug?",
        "calls": [("map_third_party_deps", {"package_name": "werkzeug"})],
        "baseline_files": "IMPORTERS:werkzeug",
        "truth": "every function in a file that imports werkzeug",
        "verdict": ('wrong', '0 results: ingest stores no Package nodes (import-prefix bug)'),
    },
]

REPOS = {
    "fixture": {
        "path": "tests/fixtures/fullstack_app",
        "repo_id": "bench_fixture",
        "questions": FIXTURE,
    },
    "fastapi-template": {
        "path": ".bench/repos/full-stack-fastapi-template",
        "repo_id": "bench_fastapi_tpl",
        "questions": FASTAPI_TEMPLATE,
    },
    "flask": {
        "path": ".bench/repos/flask",
        "repo_id": "bench_flask",
        "questions": FLASK,
    },
}
