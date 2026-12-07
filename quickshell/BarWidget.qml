// {§plugin-manifest} {§bar-widget}
// Passive Watch bar widget for plurnk.omarchy; delegates all I/O to singleton Service.qml.
import QtQuick
import qs.Commons
import qs.Commons as Commons
import qs.Ui

BarWidget {
  id: root
  moduleName: "plurnk.omarchy"

  property var service: root.bar && root.bar.shell
    ? root.bar.shell.serviceFor("plurnk.omarchy")
    : null

  readonly property string daemonState: service ? service.daemonState : "hibernated"
  readonly property int activeCount: service ? service.activeSessionsCount : 0
  readonly property int childCount: service ? service.runningChildrenCount : 0
  readonly property int streamingCount: service ? service.streamingCount : 0
  readonly property int attentionCount: service ? service.attentionCount : 0
  readonly property int workspaceCount: service ? service.workspaceCount : 0
  readonly property bool showIdleCount: Boolean(setting("showIdleCount", false))

  readonly property string labelText: {
    if (attentionCount > 0) return String(attentionCount)
    if (activeCount > 0) {
      return childCount > 0 ? (String(activeCount) + "·" + String(childCount) + "w") : String(activeCount)
    }
    if (showIdleCount && workspaceCount > 0) return String(workspaceCount)
    return ""
  }

  function sanitizePlainTooltip(raw) {
    return String(raw || "").replace(/[<>&]/g, "")
  }

  readonly property string tooltipText: {
    if (attentionCount > 0) {
      return sanitizePlainTooltip("Plurnk · " + String(attentionCount) + " pending gate" + (attentionCount === 1 ? "" : "s") + " awaiting review")
    }
    if (activeCount > 0) {
      return sanitizePlainTooltip("Plurnk · " + String(activeCount) + " active session" + (activeCount === 1 ? "" : "s")
        + (childCount > 0 ? (" (" + String(childCount) + " child)") : ""))
    }
    if (daemonState === "running") return sanitizePlainTooltip("Plurnk · idle (" + String(workspaceCount) + " workspaces)")
    if (daemonState === "offline") return "Plurnk · offline"
    return "Plurnk · hibernated (click to inspect)"
  }

  readonly property color fgColor: {
    if (attentionCount > 0) return root.bar ? root.bar.urgent : Commons.Color.urgent
    return root.bar ? root.bar.foreground : Commons.Color.foreground
  }

  implicitWidth: root.vertical ? root.barSize : Math.max(root.barSize, contentRow.implicitWidth + Style.space(12))
  implicitHeight: root.vertical ? Math.max(root.barSize, contentRow.implicitHeight + Style.space(10)) : root.barSize

  Row {
    id: contentRow
    anchors.centerIn: parent
    spacing: Style.space(5)

    PlurnkIcon {
      anchors.verticalCenter: parent.verticalCenter
      iconSize: Style.font.icon
      color: root.fgColor
      accentColor: Commons.Color.accent
      urgentColor: root.bar ? root.bar.urgent : Commons.Color.urgent
      streaming: root.streamingCount > 0
      hibernated: root.daemonState === "hibernated"
      attentionCount: root.attentionCount
    }

    Text {
      textFormat: Text.PlainText
      visible: !root.vertical && root.labelText.length > 0
      anchors.verticalCenter: parent.verticalCenter
      text: root.labelText
      color: root.fgColor
      font.family: root.bar && root.bar.fontFamily ? root.bar.fontFamily : Style.font.family
      font.pixelSize: Style.font.bodySmall
      font.bold: root.attentionCount > 0
    }
  }

  MouseArea {
    id: hitArea
    anchors.fill: parent
    hoverEnabled: true
    acceptedButtons: Qt.LeftButton | Qt.MiddleButton | Qt.RightButton
    cursorShape: Qt.PointingHandCursor

    onEntered: {
      if (root.bar) root.bar.showTooltip(root, root.tooltipText)
    }
    onExited: {
      if (root.bar) root.bar.hideTooltip(root)
    }
    onClicked: function(mouse) {
      if (!root.bar) return
      root.bar.hideTooltip(root)
      if (mouse.button === Qt.MiddleButton) {
        if (root.service) root.service.openWeb("", "")
        else root.bar.run("plurnk-omarchy web")
      } else if (mouse.button === Qt.RightButton) {
        if (root.service) root.service.openTerminal("", "")
        else root.bar.run("plurnk-omarchy launch")
      } else if (root.bar.shell && typeof root.bar.shell.toggle === "function") {
        root.bar.shell.toggle("plurnk.omarchy", "{}")
      } else {
        root.bar.run("omarchy-shell shell toggle plurnk.omarchy '{}'")
      }
    }
  }
}
