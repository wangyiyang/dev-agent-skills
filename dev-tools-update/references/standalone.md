# 独立运行

只需 Python 3.9+，macOS 或 Linux；不需要 Agent、Hermes 或安装 Python 包。Windows 原生环境未支持。先获得并审核仓库版本，在该 skill 目录运行：

```bash
python3 scripts/dev_tools_update.py --help
python3 scripts/dev_tools_update.py --tool grok          # 预览，不运行版本检查或更新
python3 scripts/dev_tools_update.py --tool grok --apply  # 真正执行
```

不指定 `--tool` 或 `--all` 会报错，不会隐式批量更新。工具名：`grok`、`agy`、`pi`、`pi-extensions`、`ntn`、`skills`、`agent-browser`、`codex`、`claude`、`gh`。OpenCode 不在范围内。

`codex` 使用 `brew upgrade --cask codex`，`gh` 使用 `brew upgrade gh`；`claude` 使用 `claude update`；`agent-browser` 使用 `agent-browser upgrade`；`skills` 使用 `npx skills update -g -y`，可能下载并运行 npm 代码且会更新全局 Skills，请只在信任来源时启用。其他项使用工具原生命令。适用性和版本由目标机器自行确认；本脚本不会自动安装缺失工具。

## 本机配置

手动将 `assets/config.example.json` 复制到 `~/.config/dev-tools-update/config.json`，修改 `enabled` 和可选的 `paths`，例如：

```json
{
  "enabled": ["grok", "agy", "gh"],
  "paths": {"grok": "/absolute/path/to/grok"}
}
```

`paths` 的键是可执行文件名（如 `pi`、`brew`、`npx`），值为绝对路径；无需配置的路径可省略。配置是可信本地输入，不要使用不信任的配置。无路径配置时查找 PATH；`ntn` 先尝试 `~/.local/bin/ntn`。`ntn` 自动更新仅支持此路径的官方独立普通文件，拒绝覆盖符号链接、npm 或 Homebrew 安装，其他安装方式需用相应包管理器更新。通过 `--config /absolute/path/config.json` 可选择其他配置。

```bash
python3 scripts/dev_tools_update.py --all                  # 只预览启用项
python3 scripts/dev_tools_update.py --all --apply          # 确认后执行启用项
python3 scripts/dev_tools_update.py --tool gh --apply --timeout 120
python3 -m unittest discover -s tests -v
```

默认每个命令最多运行 300 秒；`ntn` 的版本查询使用该时间限制，下载有单独的 90 秒网络限时。单项失败或超时不阻止其他已选项，最终退出码为非零。任何选中工具缺失时先整体退出，不做部分更新。同一用户的更新运行以本地锁防止重叠。`ntn` 的非交互 `update --json` 可能只查询、不安装；发现新版本时，脚本通过 `curl` 下载官方发布包及 SHA-256 校验和，核对后验证暂存文件版本并原子替换、回读。其他工具退出码为零只代表命令完成，不能保证版本发生变化。

## 定时运行

由本机调度器执行经审核的固定版本和本机配置，明确工作目录、PATH、日志、通知及网络失败处理；每台电脑分别配置。脚本本身不会注册任务、推送消息或同步 Git 仓库。网络不通时不要静默声称成功；升级输出可能包含本机信息，日志留在本机并限制访问。不要提交真实配置、密钥或日志。使用 Hermes 时，以当前版本的 `no_agent` 脚本目录约束部署，不要直接同步 `~/.hermes/cron/jobs.json` 或完整主目录。
