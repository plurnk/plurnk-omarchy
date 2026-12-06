// {§plugin-manifest} Singleton background service entry point for plurnk.omarchy.
import QtQuick

Item {
  id: root
  visible: false

  property string omarchyPath: ""
  property var shell: null
  property var manifest: null
  property var pluginRegistry: null

  property string daemonState: "hibernated"
  property int activeSessionsCount: 0
  property int runningChildrenCount: 0
  property int attentionCount: 0
}
