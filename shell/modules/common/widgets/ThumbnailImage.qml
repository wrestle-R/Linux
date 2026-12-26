import QtQuick
import Quickshell
import Quickshell.Io
import qs.modules.common
import qs.modules.common.widgets
import qs.modules.common.functions

/**
 * Thumbnail image. It currently generates to the right place at the right size, but does not handle metadata/maintenance on modification.
 * See Freedesktop's spec: https://specifications.freedesktop.org/thumbnail-spec/thumbnail-spec-latest.html
 */
StyledImage {
    id: root

    property bool generateThumbnail: true
    required property string sourcePath
    property string thumbnailSizeName: Images.thumbnailSizeNameForDimensions(sourceSize.width, sourceSize.height)
    property string thumbnailPath: {
        if (sourcePath.length == 0) return;
        const resolvedUrlWithoutFileProtocol = FileUtils.trimFileProtocol(`${Qt.resolvedUrl(sourcePath)}`);
        const encodedUrlWithoutFileProtocol = resolvedUrlWithoutFileProtocol.split("/").map(part => encodeURIComponent(part)).join("/");
        const md5Hash = Qt.md5(`file://${encodedUrlWithoutFileProtocol}`);
        return `${Directories.genericCache}/thumbnails/${thumbnailSizeName}/${md5Hash}.png`;
    }
    source: thumbnailPath

    asynchronous: true
    smooth: true
    mipmap: false

    opacity: status === Image.Ready ? 1 : 0
    Behavior on opacity {
        animation: Appearance.animation.elementMoveFast.numberAnimation.createObject(this)
    }

    onThumbnailPathChanged: generateDelay.restart()
    Timer {
        id: generateDelay
        interval: 100
        onTriggered: {
            if (!root.generateThumbnail || !root.sourcePath || !root.thumbnailPath) return;
            if (thumbnailGeneration.running) {
                restart();
                return;
            }
            thumbnailGeneration.output = FileUtils.trimFileProtocol(root.thumbnailPath);
            thumbnailGeneration.exec(["bash", "-c",
                '[ -f "$2" ] && exit 0; nice -n 10 magick -limit thread 1 -limit memory 96MiB -limit map 192MiB "$1" -resize "$3" "$2" && exit 42; exit 1',
                "thumbnail", root.sourcePath, thumbnailGeneration.output,
                Images.thumbnailSizes[root.thumbnailSizeName] + "x" + Images.thumbnailSizes[root.thumbnailSizeName]]);
        }
    }
    Process {
        id: thumbnailGeneration
        property string output
        onExited: (exitCode, exitStatus) => {
            if (exitCode === 42 && output === FileUtils.trimFileProtocol(root.thumbnailPath)) { // Force reload if thumbnail had to be generated
                root.source = "";
                root.source = Qt.binding(() => root.thumbnailPath); // Force reload
            }
        }
    }
}
