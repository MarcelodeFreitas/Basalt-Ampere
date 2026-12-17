#include "start.hpp"

#include "basalt/log.hpp"
#include "basalt/platform/file.hpp"
#include "basalt/platform/process.hpp"
#include "basalt/platform/system.hpp"

#include <cerrno>
#include <cstdlib>
#include <cstring>

namespace basalt::program::cli {

/// `basalt start [AGENT] [agent args...] | basalt stop | basalt status`: the launcher verbs.  The arguments go to the
/// Python orchestrator (serve/start.py), which spawns the server detached and, for `start AGENT`, merges the agent's
/// config and launches the agent in the foreground.  --python names the interpreter the orchestrator runs under;
/// --config paths are made absolute, the way `basalt serve` makes them; `start` also gets `--engine-bin`, so the
/// orchestrator spawns this binary and a build tree and an installed copy both start the one they were invoked from.
/// Only returns on failure.
int launcher_subcommand(int argc, char** argv) {
    std::string python;
    std::vector<std::string> extra;
    // the working directory changes below: the paths the orchestrator reads must not depend on it
    auto absolute = [](const std::string& path) {
        std::string real;
        if (!basalt::platform::absolute_path(path, real)) {
            basalt::log::error("basalt start", "cannot open %s", path.c_str());
            std::exit(1);
        }
        return real;
    };
    for (int i = 2; i < argc; ++i) {
        const std::string a = argv[i];
        auto value = [&]() -> std::string {
            if (i + 1 >= argc) { basalt::log::error("basalt start", "%s needs a value", a.c_str()); std::exit(2); }
            return argv[++i];
        };
        // the `--config=FILE` spelling takes the same path handling as the two-word form
        auto joined = [&](const char* flag) -> const char* {
            const size_t n = std::strlen(flag);
            return a.size() > n && a.compare(0, n, flag) == 0 && a[n] == '=' ? a.c_str() + n + 1 : nullptr;
        };
        if (const char* v = joined("--config")) extra.insert(extra.end(), {"--config", absolute(v)});
        else if (a == "--python") python = value();
        else if (a == "--config") extra.insert(extra.end(), {"--config", absolute(value())});
        else extra.push_back(a);
    }
    const std::string exe = basalt::platform::module_path();
    if (exe.empty()) { basalt::log::error("basalt start", "cannot find this binary"); return 1; }
    const std::string src_dir = basalt::platform::install_root();
    if (src_dir.empty()) { basalt::log::error("basalt start", "cannot find the directory above this binary"); return 1; }
    if (python.empty()) python = basalt::platform::python_interpreter(src_dir);
    if (basalt::platform::set_working_dir(src_dir) != 0) {
        basalt::log::error("basalt start", "cannot enter %s", src_dir.c_str());
        return 1;
    }
    std::vector<std::string> args = {python, "-m", "serve.start", std::string(argv[1])};
    if (std::strcmp(argv[1], "start") == 0) args.insert(args.end(), {"--engine-bin", exe});
    args.insert(args.end(), extra.begin(), extra.end());
    // Does not return when it works. Windows has no exec, so this process waits for the orchestrator and ends with
    // its exit code. Reaching the line below means Python never started, and errno says why.
    basalt::platform::exec_replacing(args);
    basalt::log::error("basalt start", "cannot run %s: %s", python.c_str(), std::strerror(errno));
    return 1;
}

}  // namespace basalt::program::cli