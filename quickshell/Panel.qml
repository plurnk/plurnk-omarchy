// {§plugin-manifest} Summonable panel entry point for plurnk.omarchy.
import QtQuick
import qs.Commons
import qs.Commons as Commons

Item {
  id: root
  visible: false

  property string omarchyPath: ""
  property var shell: null
  property var manifest: null
  property var pluginRegistry: null
  property bool panelOpen: false

  readonly property color foreground: Commons.Color.popups.text

  function open(payloadJson) {
    void payloadJson
    panelOpen = true
  }

  function close() {
    panelOpen = false
  }
}
