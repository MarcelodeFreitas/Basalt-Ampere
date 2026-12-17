#include "start.hpp"

#include "basalt/log.hpp"
#include "basalt/platform/file.hpp"
#include "basalt/platform/process.hpp"
#include "basalt/platform/system.hpp"

#include <cerrno>
#include <cstring>

namespace basalt::program::cli {

/// `basalt start [AGENT] [agent args...] | basalt stop | basalt status`: the launcher verbs.  All arguments go to the
/// Python orchestrator (serve/start.py) untouched; it spawns the server detached and, for `start AGENT`, merges the
/// agent's config and launches the agent in the foreground.  BASALT_EXE tells the orchestrator which binary to spawn
/// when it brings the server up, so a build tree and an installed copy both start the binary they were invoked from.
/// Only returns on failure.
int launcher_subcommand(int argc, char** argv) {
    std::string python;
    for (int i = 2; i < argc; ++i) {
        if (std::strcmp(argv[i], "--python") == 0 && i + 1 < argc) { python = argv[++i]; }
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
    basalt::platform::set_env("BASALT_EXE", exe);
    std::vector<std::string> args = {python, "-m", "serve.start"};
    for (int i = 1; i < argc; ++i) args.push_back(argv[i]);
    // Does not return when it works. Windows has no exec, so this process waits for the orchestrator and ends with
    // its exit code. Reaching the line below means Python never started, and errno says why.
    basalt::platform::exec_replacing(args);
    basalt::log::error("basalt start", "cannot run %s: %s", python.c_str(), std::strerror(errno));
    return 1;
}

}  // namespace basalt::program::cli
