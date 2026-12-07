// {§bar-widget} Native vector glyph and status/attention badges for plurnk.omarchy.
import QtQuick
import qs.Commons
import qs.Commons as Commons
import qs.Ui

Item {
  id: root

  property real iconSize: Style.font.icon
  property color color: Commons.Color.foreground
  property color accentColor: Commons.Color.accent
  property color urgentColor: Commons.Color.urgent
  property bool streaming: false
  property bool hibernated: false
  property int attentionCount: 0

  width: iconSize
  height: iconSize
  implicitWidth: iconSize
  implicitHeight: iconSize

  readonly property real stroke: Math.max(1.5, Math.round(iconSize * 0.12))
  readonly property real frameInset: Math.max(1, Math.round(iconSize * 0.08))

  // Outer prompt-frame glyph rendered with native Rectangles so crispness holds at 12-24px.
  Rectangle {
    anchors.fill: parent
    anchors.margins: root.frameInset
    radius: Style.cornerRadius > 0 ? Math.max(2, Math.min(Style.cornerRadius, width * 0.28)) : 0
    color: "transparent"
    border.width: root.stroke
    border.color: root.color
    opacity: root.hibernated ? 0.48 : 1.0
  }

  // Prompt chevron/stem inside the frame.
  Rectangle {
    width: Math.max(3, parent.width * 0.34)
    height: root.stroke
    radius: height / 2
    color: root.streaming ? root.accentColor : root.color
    opacity: root.hibernated ? 0.48 : 1.0
    anchors.left: parent.left
    anchors.leftMargin: root.frameInset + root.stroke * 1.6
    anchors.verticalCenter: parent.verticalCenter
  }

  // Active streaming indicator dot (top-right).
  Rectangle {
    visible: root.streaming && root.attentionCount === 0
    width: Math.max(5, root.iconSize * 0.32)
    height: width
    radius: width / 2
    color: root.accentColor
    anchors.right: parent.right
    anchors.top: parent.top
  }

  // Pending 202 proposal / interaction attention badge (bottom-right).
  BorderSurface {
    visible: root.attentionCount > 0
    width: Math.max(8, root.iconSize * 0.46)
    height: width
    radius: width / 2
    color: root.urgentColor
    anchors.right: parent.right
    anchors.bottom: parent.bottom
    borderSpec: Border.flat(Commons.Color.popups.background, 1)

    Text {
      textFormat: Text.PlainText
      anchors.centerIn: parent
      text: root.attentionCount > 9 ? "+" : String(root.attentionCount)
      color: Commons.Color.background
      font.family: Style.font.family
      font.pixelSize: Math.max(6, parent.height * 0.68)
      font.bold: true
    }
  }
}
