// {§plugin-manifest} {§proposal-panel}
// Wayland layer-shell 202 proposal review, session inspector, and quick-launcher overlay for plurnk.omarchy.
import QtQuick
import Quickshell
import Quickshell.Wayland
import qs.Commons
import qs.Commons as Commons
import qs.Ui

Item {
  id: root

  property string omarchyPath: ""
  property var shell: null
  property var manifest: null
  property var pluginRegistry: null
  property var service: null
  property bool opened: false

  readonly property var activeService: root.service
    ? root.service
    : (root.shell && typeof root.shell.serviceFor === "function"
        ? root.shell.serviceFor("plurnk.omarchy")
        : null)

  readonly property string daemonState: activeService ? activeService.daemonState : "hibernated"
  readonly property var proposals: activeService ? activeService.proposals : []
  readonly property var interactions: activeService ? activeService.interactions : []
  readonly property var sessions: activeService ? activeService.sessions : []
  readonly property int activeCount: activeService ? activeService.activeSessionsCount : 0
  readonly property int childCount: activeService ? activeService.runningChildrenCount : 0
  readonly property int attentionCount: activeService ? activeService.attentionCount : 0

  readonly property color cardBg: Commons.Color.popups.background
  readonly property color textFg: Commons.Color.popups.text
  readonly property color accentFg: Commons.Color.accent
  readonly property color urgentFg: Commons.Color.urgent
  readonly property color warningFg: Commons.Color.warning
  readonly property color mutedFg: Qt.rgba(
    Commons.Color.popups.text.r * 0.58 + Commons.Color.muted.r * 0.42,
    Commons.Color.popups.text.g * 0.58 + Commons.Color.muted.g * 0.42,
    Commons.Color.popups.text.b * 0.58 + Commons.Color.muted.b * 0.42,
    1.0
  )
  readonly property bool isLightBg: (cardBg.r * 0.299 + cardBg.g * 0.587 + cardBg.b * 0.114) > 0.5
  readonly property color diffAddFg: isLightBg ? "#1b7200" : "#3fb950"
  readonly property int chipRadius: Style.cornerRadius > 0 ? Math.max(2, Style.cornerRadius) : 0
  readonly property int topBarOffset: (root.shell && root.shell.bar ? root.shell.bar.barSize : Style.space(32)) + Style.gapsOut

  function open(payloadJson) {
    void payloadJson
    root.opened = true
    Qt.callLater(function() {
      if (root.opened) focusRoot.forceActiveFocus()
    })
  }

  function close() {
    root.opened = false
  }

  function isOpen() {
    return root.opened ? "true" : "false"
  }

  function requestClose() {
    if (root.shell && typeof root.shell.hide === "function") {
      root.shell.hide("plurnk.omarchy")
    } else {
      root.opened = false
    }
  }

  function formatDiffLines(diffText) {
    var raw = String(diffText || "")
    if (!raw) return []
    return raw.split("\n").slice(0, 80)
  }

  function diffLineColor(line) {
    var s = String(line || "")
    if (s.indexOf("+++") === 0 || s.indexOf("---") === 0) return root.mutedFg
    if (s.indexOf("@@") === 0) return root.accentFg
    if (s.indexOf("+") === 0) return root.diffAddFg
    if (s.indexOf("-") === 0) return root.urgentFg
    return root.textFg
  }

  PanelWindow {
    id: overlayWindow
    visible: root.opened || cardFrame.opacity > 0
    color: "transparent"
    exclusionMode: ExclusionMode.Ignore

    WlrLayershell.namespace: "plurnk-omarchy-panel"
    WlrLayershell.layer: WlrLayer.Overlay
    WlrLayershell.keyboardFocus: root.opened ? WlrKeyboardFocus.OnDemand : WlrKeyboardFocus.None

    anchors {
      top: true
      bottom: true
      left: true
      right: true
    }

    onVisibleChanged: {
      if (visible && root.opened) {
        Qt.callLater(function() {
          if (root.opened) focusRoot.forceActiveFocus()
        })
      }
    }

    Rectangle {
      id: scrim
      anchors.fill: parent
      color: Qt.rgba(0, 0, 0, root.isLightBg ? 0.14 : 0.32)
      opacity: root.opened ? 1 : 0
      Behavior on opacity {
        NumberAnimation {
          duration: Style.duration(140)
          easing.type: Easing.OutCubic
        }
      }

      MouseArea {
        anchors.fill: parent
        onClicked: root.requestClose()
      }
    }

    FocusScope {
      id: focusRoot
      anchors.fill: parent
      focus: true

      Keys.onEscapePressed: root.requestClose()

      BorderSurface {
        id: cardFrame
        width: Math.min(640, Math.max(460, overlayWindow.width - Style.space(32)))
        height: Math.min(
          Math.max(320, overlayWindow.height - root.topBarOffset - Style.gapsOut - Style.space(16)),
          headerSurface.height + bodyColumn.implicitHeight + Style.space(48)
        )
        anchors.top: parent.top
        anchors.right: parent.right
        anchors.topMargin: root.topBarOffset
        anchors.rightMargin: Math.max(Style.space(12), Style.gapsOut)

        radius: Style.cornerRadius
        color: root.cardBg
        borderSpec: Border.surfaceSpec("popups", "border", Commons.Color.popups.border, Math.max(1, Style.space(2)))

        opacity: root.opened ? 1 : 0
        scale: root.opened ? 1 : 0.97
        transformOrigin: Item.TopRight

        Behavior on opacity {
          NumberAnimation {
            duration: Style.duration(160)
            easing.type: Easing.OutCubic
          }
        }
        Behavior on scale {
          NumberAnimation {
            duration: Style.duration(180)
            easing.type: Easing.Bezier
            easing.bezierCurve: Style.easeOut
          }
        }

        // Absorb clicks inside the card so only outside scrim clicks dismiss.
        MouseArea {
          anchors.fill: parent
        }

        Column {
          anchors.fill: parent
          anchors.margins: Style.space(16)
          spacing: Style.space(12)

          // ---- Header & Quick Launchers ----
          BorderSurface {
            id: headerSurface
            width: parent.width
            height: headerCol.implicitHeight + Style.space(20)
            radius: Style.cornerRadius
            color: Qt.rgba(root.textFg.r, root.textFg.g, root.textFg.b, 0.04)
            borderSpec: Border.flat(Commons.Color.popups.border, 1)

            Column {
              id: headerCol
              anchors.fill: parent
              anchors.margins: Style.space(10)
              spacing: Style.space(8)

              Row {
                width: parent.width
                spacing: Style.space(8)

                PlurnkIcon {
                  anchors.verticalCenter: parent.verticalCenter
                  iconSize: Style.space(20)
                  color: root.textFg
                  accentColor: root.accentFg
                  urgentColor: root.urgentFg
                  streaming: root.activeCount > 0
                  hibernated: root.daemonState === "hibernated"
                  attentionCount: root.attentionCount
                }

                Text {
                  textFormat: Text.PlainText
                  anchors.verticalCenter: parent.verticalCenter
                  text: "Plurnk"
                  color: root.textFg
                  font.family: Style.font.family
                  font.pixelSize: Style.font.heading
                  font.bold: true
                }

                Rectangle {
                  anchors.verticalCenter: parent.verticalCenter
                  radius: root.chipRadius
                  color: root.daemonState === "running"
                    ? Qt.rgba(root.accentFg.r, root.accentFg.g, root.accentFg.b, 0.16)
                    : Qt.rgba(root.mutedFg.r, root.mutedFg.g, root.mutedFg.b, 0.18)
                  width: stateLabel.implicitWidth + Style.space(12)
                  height: stateLabel.implicitHeight + Style.space(4)

                  Text {
                    id: stateLabel
                    textFormat: Text.PlainText
                    anchors.centerIn: parent
                    text: root.daemonState
                    color: root.daemonState === "running" ? root.accentFg : root.mutedFg
                    font.family: Style.font.family
                    font.pixelSize: Style.font.caption
                    font.bold: true
                  }
                }

                Text {
                  textFormat: Text.PlainText
                  anchors.verticalCenter: parent.verticalCenter
                  text: String(root.activeCount) + " active"
                    + (root.childCount > 0 ? (" · " + String(root.childCount) + " child") : "")
                    + (root.attentionCount > 0 ? (" · " + String(root.attentionCount) + " review") : "")
                  color: root.attentionCount > 0 ? root.urgentFg : root.mutedFg
                  font.family: Style.font.family
                  font.pixelSize: Style.font.bodySmall
                }
              }

              Row {
                spacing: Style.space(8)

                ActionChip {
                  label: "Terminal"
                  accent: true
                  onClicked: {
                    if (root.activeService) root.activeService.openTerminal("", "")
                    root.requestClose()
                  }
                }

                ActionChip {
                  label: "Web App"
                  onClicked: {
                    if (root.activeService) root.activeService.openWeb("", "")
                    root.requestClose()
                  }
                }

                ActionChip {
                  label: "New in Focused Folder"
                  onClicked: {
                    if (root.activeService) root.activeService.spawnFocusedSession()
                    root.requestClose()
                  }
                }

                ActionChip {
                  label: root.daemonState === "hibernated" ? "Wake Daemon" : "Refresh"
                  onClicked: {
                    if (!root.activeService) return
                    if (root.daemonState === "hibernated") root.activeService.wake()
                    else root.activeService.refresh()
                  }
                }
              }
            }
          }

          // ---- Scrollable Proposals, Questions & Sessions ----
          Flickable {
            id: bodyScroll
            width: parent.width
            height: Math.max(0, parent.height - headerSurface.height - Style.space(12))
            contentWidth: width
            contentHeight: bodyColumn.implicitHeight
            boundsBehavior: Flickable.StopAtBounds
            interactive: contentHeight > height
            clip: true

            Column {
              id: bodyColumn
              width: bodyScroll.width
              spacing: Style.space(12)

              // Pending 202 Proposals
              Text {
                textFormat: Text.PlainText
                visible: root.proposals.length > 0
                text: "Pending 202 Proposals (" + String(root.proposals.length) + ")"
                color: root.urgentFg
                font.family: Style.font.family
                font.pixelSize: Style.font.title
                font.bold: true
              }

              Repeater {
                model: root.proposals

                delegate: BorderSurface {
                  required property var modelData
                  width: bodyScroll.width
                  height: propCol.implicitHeight + Style.space(20)
                  radius: Style.cornerRadius
                  color: Qt.rgba(root.urgentFg.r, root.urgentFg.g, root.urgentFg.b, 0.06)
                  borderSpec: Border.flat(root.urgentFg, 1)

                  Column {
                    id: propCol
                    anchors.fill: parent
                    anchors.margins: Style.space(10)
                    spacing: Style.space(8)

                    Row {
                      width: parent.width
                      spacing: Style.space(8)

                      Text {
                        textFormat: Text.PlainText
                        text: String(modelData.workspaceName || "") + "#" + String(modelData.sessionName || "")
                        color: root.accentFg
                        font.family: "monospace"
                        font.pixelSize: Style.font.caption
                        font.bold: true
                      }

                      Text {
                        textFormat: Text.PlainText
                        text: "· " + String(modelData.coordinate || "")
                        color: root.mutedFg
                        font.family: "monospace"
                        font.pixelSize: Style.font.caption
                      }

                      Text {
                        textFormat: Text.PlainText
                        visible: Boolean(modelData.expiresAt)
                        text: "· expires " + String(modelData.expiresAt || "")
                        color: root.warningFg
                        font.family: Style.font.family
                        font.pixelSize: Style.font.caption
                      }
                    }

                    Text {
                      textFormat: Text.PlainText
                      width: parent.width
                      text: String(modelData.title || modelData.target || "Pending proposal")
                      color: root.textFg
                      font.family: Style.font.family
                      font.pixelSize: Style.font.body
                      font.bold: true
                      wrapMode: Text.Wrap
                    }

                    Rectangle {
                      visible: String(modelData.diff || "").length > 0
                      width: parent.width
                      height: Math.min(180, diffCol.implicitHeight + Style.space(12))
                      radius: Math.max(0, Style.cornerRadius - 2)
                      color: Qt.rgba(root.textFg.r, root.textFg.g, root.textFg.b, 0.06)
                      border.width: 1
                      border.color: Commons.Color.popups.border
                      clip: true

                      Flickable {
                        anchors.fill: parent
                        anchors.margins: Style.space(6)
                        contentWidth: width
                        contentHeight: diffCol.implicitHeight
                        interactive: contentHeight > height
                        clip: true

                        Column {
                          id: diffCol
                          width: parent.width
                          spacing: 1

                          Repeater {
                            model: root.formatDiffLines(modelData.diff)
                            delegate: Text {
                              required property var modelData
                              textFormat: Text.PlainText
                              width: diffCol.width
                              text: String(modelData)
                              color: root.diffLineColor(modelData)
                              font.family: "monospace"
                              font.pixelSize: Style.font.caption
                              elide: Text.ElideRight
                            }
                          }
                        }
                      }
                    }

                    Row {
                      spacing: Style.space(8)

                      ActionChip {
                        label: "Accept"
                        accent: true
                        onClicked: {
                          if (root.activeService) {
                            root.activeService.settleProposal(
                              modelData.workspaceId,
                              modelData.sessionName,
                              modelData.coordinate,
                              "accept"
                            )
                          }
                        }
                      }

                      ActionChip {
                        label: "Reject"
                        danger: true
                        onClicked: {
                          if (root.activeService) {
                            root.activeService.settleProposal(
                              modelData.workspaceId,
                              modelData.sessionName,
                              modelData.coordinate,
                              "reject"
                            )
                          }
                        }
                      }

                      ActionChip {
                        label: "Cancel Loop"
                        onClicked: {
                          if (root.activeService) {
                            root.activeService.cancelSession(modelData.workspaceId, modelData.sessionName)
                          }
                        }
                      }

                      ActionChip {
                        label: "Open in Plurnk"
                        onClicked: {
                          if (root.activeService) {
                            root.activeService.openWeb(modelData.workspaceName, modelData.sessionName)
                          }
                          root.requestClose()
                        }
                      }
                    }
                  }
                }
              }

              // Pending Client Interactions / Questions
              Text {
                textFormat: Text.PlainText
                visible: root.interactions.length > 0
                text: "Pending Questions (" + String(root.interactions.length) + ")"
                color: root.warningFg
                font.family: Style.font.family
                font.pixelSize: Style.font.title
                font.bold: true
              }

              Repeater {
                model: root.interactions

                delegate: BorderSurface {
                  required property var modelData
                  width: bodyScroll.width
                  height: interCol.implicitHeight + Style.space(18)
                  radius: Style.cornerRadius
                  color: Qt.rgba(root.warningFg.r, root.warningFg.g, root.warningFg.b, 0.08)
                  borderSpec: Border.flat(root.warningFg, 1)

                  Column {
                    id: interCol
                    anchors.fill: parent
                    anchors.margins: Style.space(9)
                    spacing: Style.space(6)

                    Text {
                      textFormat: Text.PlainText
                      text: String(modelData.workspaceName || "") + "#" + String(modelData.sessionName || "")
                      color: root.accentFg
                      font.family: "monospace"
                      font.pixelSize: Style.font.caption
                      font.bold: true
                    }

                    Text {
                      textFormat: Text.PlainText
                      width: parent.width
                      text: String(modelData.message || "Question awaiting answer")
                      color: root.textFg
                      font.family: Style.font.family
                      font.pixelSize: Style.font.body
                      wrapMode: Text.Wrap
                    }

                    Row {
                      spacing: Style.space(8)
                      ActionChip {
                        label: "Answer in Plurnk Web"
                        accent: true
                        onClicked: {
                          if (root.activeService) root.activeService.openWeb(modelData.workspaceName, modelData.sessionName)
                          root.requestClose()
                        }
                      }
                      ActionChip {
                        label: "Cancel Loop"
                        onClicked: {
                          if (root.activeService) root.activeService.cancelSession(modelData.workspaceId, modelData.sessionName)
                        }
                      }
                    }
                  }
                }
              }

              // Sessions Overview
              Text {
                textFormat: Text.PlainText
                text: "Sessions (" + String(root.sessions.length) + ")"
                color: root.textFg
                font.family: Style.font.family
                font.pixelSize: Style.font.title
                font.bold: true
              }

              Text {
                textFormat: Text.PlainText
                visible: root.sessions.length === 0
                text: root.daemonState === "hibernated"
                  ? "Plurnk daemon is hibernated (0 MB RSS). Launch a session or click Wake Daemon to inspect."
                  : "No active or recent sessions."
                color: root.mutedFg
                font.family: Style.font.family
                font.pixelSize: Style.font.body
                wrapMode: Text.Wrap
                width: bodyScroll.width
              }

              Repeater {
                model: root.sessions

                delegate: BorderSurface {
                  required property var modelData
                  width: bodyScroll.width
                  height: sessCol.implicitHeight + Style.space(18)
                  radius: Style.cornerRadius
                  color: Qt.rgba(root.textFg.r, root.textFg.g, root.textFg.b, 0.03)
                  borderSpec: Border.flat(Commons.Color.popups.border, 1)

                  Column {
                    id: sessCol
                    anchors.fill: parent
                    anchors.margins: Style.space(9)
                    spacing: Style.space(5)

                    Row {
                      width: parent.width
                      spacing: Style.space(8)

                      Text {
                        textFormat: Text.PlainText
                        text: String(modelData.workspaceName || "") + "#" + String(modelData.name || "")
                        color: root.textFg
                        font.family: "monospace"
                        font.pixelSize: Style.font.body
                        font.bold: true
                      }

                      Text {
                        textFormat: Text.PlainText
                        visible: modelData.kind === "work" || modelData.kind === "fork"
                        text: "[" + String(modelData.kind) + "]"
                        color: root.accentFg
                        font.family: "monospace"
                        font.pixelSize: Style.font.caption
                      }

                      Text {
                        textFormat: Text.PlainText
                        text: String(modelData.lifecycle || "idle")
                        color: modelData.lifecycle === "running"
                          ? root.accentFg
                          : (modelData.lifecycle === "parked" ? root.warningFg : root.mutedFg)
                        font.family: Style.font.family
                        font.pixelSize: Style.font.caption
                        font.bold: modelData.lifecycle === "running"
                      }
                    }

                    Text {
                      textFormat: Text.PlainText
                      visible: String(modelData.title || "").length > 0
                      width: parent.width
                      text: String(modelData.title || "")
                      color: root.textFg
                      font.family: Style.font.family
                      font.pixelSize: Style.font.bodySmall
                      elide: Text.ElideRight
                    }

                    Text {
                      textFormat: Text.PlainText
                      visible: String(modelData.replyExcerpt || "").length > 0
                      width: parent.width
                      text: String(modelData.replyExcerpt || "")
                      color: root.mutedFg
                      font.family: Style.font.family
                      font.pixelSize: Style.font.bodySmall
                      maximumLineCount: 2
                      wrapMode: Text.Wrap
                      elide: Text.ElideRight
                    }

                    Row {
                      spacing: Style.space(8)

                      ActionChip {
                        label: "Open Web"
                        onClicked: {
                          if (root.activeService) root.activeService.openWeb(modelData.workspaceName, modelData.name)
                          root.requestClose()
                        }
                      }

                      ActionChip {
                        label: "Open TUI"
                        onClicked: {
                          if (root.activeService) root.activeService.openTerminal(modelData.workspaceName, modelData.name)
                          root.requestClose()
                        }
                      }

                      ActionChip {
                        visible: modelData.lifecycle === "running" || modelData.lifecycle === "parked"
                        label: "Stop"
                        danger: true
                        onClicked: {
                          if (root.activeService) root.activeService.cancelSession(modelData.workspaceId, modelData.name)
                        }
                      }
                    }
                  }
                }
              }
            }
          }
        }
      }
    }
  }

  component ActionChip: Rectangle {
    id: chip
    property string label: ""
    property bool accent: false
    property bool danger: false
    signal clicked()

    radius: root.chipRadius
    width: chipText.implicitWidth + Style.space(16)
    height: chipText.implicitHeight + Style.space(8)
    color: {
      var base = chip.danger ? root.urgentFg : (chip.accent ? root.accentFg : root.textFg)
      return Qt.rgba(base.r, base.g, base.b, chipArea.containsMouse ? 0.22 : 0.11)
    }
    border.width: 1
    border.color: chip.danger ? root.urgentFg : (chip.accent ? root.accentFg : Commons.Color.popups.border)

    Text {
      id: chipText
      textFormat: Text.PlainText
      anchors.centerIn: parent
      text: chip.label
      color: chip.danger ? root.urgentFg : (chip.accent ? root.accentFg : root.textFg)
      font.family: Style.font.family
      font.pixelSize: Style.font.bodySmall
      font.bold: chip.accent || chip.danger
    }

    MouseArea {
      id: chipArea
      anchors.fill: parent
      hoverEnabled: true
      cursorShape: Qt.PointingHandCursor
      onClicked: chip.clicked()
    }
  }
}
