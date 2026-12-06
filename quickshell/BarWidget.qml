// {§plugin-manifest} Bar widget entry point for plurnk.omarchy.
import QtQuick
import qs.Commons
import qs.Commons as Commons
import qs.Ui

BarWidget {
  id: root
  moduleName: "plurnk.omarchy"

  readonly property var service: root.bar && root.bar.shell
    ? root.bar.shell.serviceFor("plurnk.omarchy")
    : null

  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  BarIconButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: "󰚩"
    onPressed: function(mouseButton) {
      if (!root.bar) return
      if (mouseButton === Qt.RightButton) {
        root.bar.run("plurnk-omarchy launch")
      } else if (root.bar.shell && typeof root.bar.shell.toggle === "function") {
        root.bar.shell.toggle("plurnk.omarchy", "{}")
      }
    }
  }
}
