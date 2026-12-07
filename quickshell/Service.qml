// {§plugin-manifest} {§watch-bridge} {§headless-service}
// Singleton headless Watch observer and ACPv2 IPC bridge for plurnk.omarchy.
import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons

Item {
  id: root
  visible: false

  property string omarchyPath: ""
  property var shell: null
  property var manifest: null
  property var pluginRegistry: null

  property string daemonUrl: Quickshell.env("PLURNK_URL") || "http://127.0.0.1:1066"
  property string daemonState: "hibernated"
  property string lastError: ""
  property int workspaceCount: 0
  property int sessionCount: 0
  property int activeSessionsCount: 0
  property int runningChildrenCount: 0
  property int streamingCount: 0
  property int proposalCount: 0
  property int interactionCount: 0
  property int attentionCount: 0
  property var workspaces: []
  property var sessions: []
  property var proposals: []
  property var interactions: []
  property var lastCommandResult: null
  property int _requestSeq: 0

  readonly property string bridgePath: {
    var url = String(Qt.resolvedUrl("bridge.py"))
    return url.indexOf("file://") === 0 ? decodeURIComponent(url.slice(7)) : url
  }

  readonly property string cliPath: {
    var url = String(Qt.resolvedUrl("../bin/plurnk-omarchy"))
    return url.indexOf("file://") === 0 ? decodeURIComponent(url.slice(7)) : "plurnk-omarchy"
  }

  function applyMessage(rawLine) {
    var msg
    try {
      msg = JSON.parse(String(rawLine || ""))
    } catch (e) {
      return
    }
    if (!msg || typeof msg !== "object") return
    if (msg.type === "command_result") {
      root.lastCommandResult = msg
      return
    }
    if (msg.type !== "state") return

    root.daemonState = String(msg.daemonState || "hibernated")
    root.lastError = String(msg.lastError || "")
    root.workspaceCount = Number(msg.workspaceCount || 0)
    root.sessionCount = Number(msg.sessionCount || 0)
    root.activeSessionsCount = Number(msg.activeSessionsCount || 0)
    root.runningChildrenCount = Number(msg.runningChildrenCount || 0)
    root.streamingCount = Number(msg.streamingCount || 0)
    root.proposalCount = Number(msg.proposalCount || 0)
    root.interactionCount = Number(msg.interactionCount || 0)
    root.attentionCount = Number(msg.attentionCount || 0)
    root.workspaces = Array.isArray(msg.workspaces) ? msg.workspaces : []
    root.sessions = Array.isArray(msg.sessions) ? msg.sessions : []
    root.proposals = Array.isArray(msg.proposals) ? msg.proposals : []
    root.interactions = Array.isArray(msg.interactions) ? msg.interactions : []
  }

  function sendBridgeCommand(payload) {
    if (!payload || typeof payload !== "object") return ""
    root._requestSeq += 1
    var reqId = "req-" + String(root._requestSeq)
    var envelope = JSON.parse(JSON.stringify(payload))
    envelope.requestId = reqId
    if (!watchProcess.running) watchProcess.running = true
    watchProcess.write(JSON.stringify(envelope) + "\n")
    return reqId
  }

  function wake() {
    return sendBridgeCommand({ op: "wake" })
  }

  function refresh() {
    return sendBridgeCommand({ op: "refresh" })
  }

  function settleProposal(workspaceId, sessionName, coordinate, decision) {
    return sendBridgeCommand({
      op: "settle",
      workspaceId: workspaceId,
      sessionName: String(sessionName || ""),
      coordinate: String(coordinate || ""),
      decision: String(decision || "reject")
    })
  }

  function cancelSession(workspaceId, sessionName) {
    return sendBridgeCommand({
      op: "cancel",
      workspaceId: workspaceId,
      sessionName: String(sessionName || "")
    })
  }

  function askHeadless(payload) {
    return sendBridgeCommand({
      op: "ask",
      prompt: String(payload.prompt || ""),
      mode: payload.mode === "review" ? "review" : "read-only",
      cwd: payload.cwd || null,
      workspace: payload.workspace || null,
      sessionName: payload.sessionName || null
    })
  }

  function runDetached(argv) {
    launcherProcess.command = argv
    launcherProcess.running = true
  }

  function resolveCliBinary() {
    return "if [[ -x \"" + root.cliPath + "\" ]]; then exec \"" + root.cliPath + "\" \"$@\"; else exec plurnk-omarchy \"$@\"; fi"
  }

  function openTerminal(workspaceName, sessionName) {
    var args = ["bash", "-c", root.resolveCliBinary(), "plurnk-omarchy", "launch"]
    if (sessionName) {
      args.push("--session")
      args.push(String(sessionName))
    }
    if (workspaceName) {
      args.push("--")
      args.push("--workspace")
      args.push(String(workspaceName))
    }
    runDetached(args)
  }

  function openWeb(workspaceName, sessionName) {
    var args = ["bash", "-c", root.resolveCliBinary(), "plurnk-omarchy", "web"]
    if (workspaceName) {
      args.push("--workspace")
      args.push(String(workspaceName))
    }
    if (sessionName) {
      args.push("--session")
      args.push(String(sessionName))
    }
    runDetached(args)
  }

  function spawnFocusedSession() {
    runDetached([
      "bash",
      "-c",
      "cwd=$(hyprctl activewindow -j 2>/dev/null | jq -r '.pid // empty' | xargs -r -I{} readlink -f /proc/{}/cwd 2>/dev/null || true); "
      + "if [[ -n \"$cwd\" && -d \"$cwd\" ]]; then cd \"$cwd\"; fi; "
      + "if [[ -x \"" + root.cliPath + "\" ]]; then exec \"" + root.cliPath + "\" launch; else exec plurnk-omarchy launch; fi"
    ])
  }

  Process {
    id: watchProcess
    command: [
      "setpriv",
      "--pdeathsig",
      "TERM",
      "/usr/bin/python3",
      root.bridgePath,
      "--url",
      root.daemonUrl,
      "watch"
    ]
    running: true
    stdinEnabled: true
    stdout: SplitParser {
      onRead: function(line) {
        root.applyMessage(line)
      }
    }
    onExited: {
      restartTimer.restart()
    }
  }

  Timer {
    id: restartTimer
    interval: 2500
    repeat: false
    onTriggered: {
      if (!watchProcess.running) watchProcess.running = true
    }
  }

  Process {
    id: launcherProcess
    running: false
  }

  // Headless IPC surface (`omarchy-shell plurnk.omarchy <method> [json]`).
  ShellIpc {
    target: "plurnk.omarchy"

    function status(): string {
      return JSON.stringify({
        daemonState: root.daemonState,
        lastError: root.lastError,
        workspaceCount: root.workspaceCount,
        sessionCount: root.sessionCount,
        activeSessionsCount: root.activeSessionsCount,
        runningChildrenCount: root.runningChildrenCount,
        streamingCount: root.streamingCount,
        proposalCount: root.proposalCount,
        interactionCount: root.interactionCount,
        attentionCount: root.attentionCount
      })
    }

    function proposals(): string {
      return JSON.stringify({
        proposals: root.proposals,
        interactions: root.interactions
      })
    }

    function settle(payloadJson: string): string {
      try {
        var req = JSON.parse(String(payloadJson || "{}"))
        var id = root.settleProposal(req.workspaceId, req.sessionName, req.coordinate || "", req.decision || "reject")
        return JSON.stringify({ ok: true, queued: true, requestId: id })
      } catch (e) {
        return JSON.stringify({ ok: false, error: String(e) })
      }
    }

    function cancel(payloadJson: string): string {
      try {
        var req = JSON.parse(String(payloadJson || "{}"))
        var id = root.cancelSession(req.workspaceId, req.sessionName)
        return JSON.stringify({ ok: true, queued: true, requestId: id })
      } catch (e) {
        return JSON.stringify({ ok: false, error: String(e) })
      }
    }

    function ask(payloadJson: string): string {
      try {
        var req = JSON.parse(String(payloadJson || "{}"))
        var id = root.askHeadless(req)
        return JSON.stringify({ ok: true, queued: true, requestId: id })
      } catch (e) {
        return JSON.stringify({ ok: false, error: String(e) })
      }
    }

    function wake(): string {
      root.wake()
      return "ok"
    }

    function refresh(): string {
      root.refresh()
      return "ok"
    }
  }
}
