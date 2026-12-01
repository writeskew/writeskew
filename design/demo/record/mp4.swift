// Encode a folder of PNG frames (f0000.png, f0001.png, ...) as an H.264 MP4 (task S5-E-01).
//   swift design/demo/record/mp4.swift <frames dir> <fps> <out.mp4> [bitrate in Mbit/s, default 3]
// Uses macOS AVFoundation, so it needs no ffmpeg. The frame size is taken from the first PNG.
import AVFoundation
import AppKit

let args = CommandLine.arguments
guard args.count >= 4, let fps = Int32(args[2]) else {
    FileHandle.standardError.write("usage: mp4.swift <frames dir> <fps> <out.mp4> [Mbit/s]\n".data(using: .utf8)!)
    exit(2)
}
let dir = URL(fileURLWithPath: args[1])
let out = URL(fileURLWithPath: args[3])
let mbit = args.count > 4 ? Double(args[4]) ?? 3 : 3
let names = try FileManager.default.contentsOfDirectory(atPath: dir.path)
    .filter { $0.hasPrefix("f") && $0.hasSuffix(".png") }.sorted()
guard let first = names.first, let probe = NSImage(contentsOf: dir.appendingPathComponent(first)),
      let probeRep = probe.representations.first else { fatalError("no frames in \(dir.path)") }
let width = probeRep.pixelsWide, height = probeRep.pixelsHigh

try? FileManager.default.removeItem(at: out)
let writer = try AVAssetWriter(outputURL: out, fileType: .mp4)
let input = AVAssetWriterInput(mediaType: .video, outputSettings: [
    AVVideoCodecKey: AVVideoCodecType.h264,
    AVVideoWidthKey: width,
    AVVideoHeightKey: height,
    AVVideoCompressionPropertiesKey: [
        AVVideoAverageBitRateKey: Int(mbit * 1_000_000),
        AVVideoProfileLevelKey: AVVideoProfileLevelH264HighAutoLevel,
        AVVideoMaxKeyFrameIntervalKey: Int(fps) * 2,
    ],
])
input.expectsMediaDataInRealTime = false
let adaptor = AVAssetWriterInputPixelBufferAdaptor(assetWriterInput: input, sourcePixelBufferAttributes: [
    kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32ARGB,
    kCVPixelBufferWidthKey as String: width,
    kCVPixelBufferHeightKey as String: height,
])
writer.add(input)
writer.startWriting()
writer.startSession(atSourceTime: .zero)

for (i, name) in names.enumerated() {
    guard let image = NSImage(contentsOf: dir.appendingPathComponent(name)),
          let cg = image.cgImage(forProposedRect: nil, context: nil, hints: nil) else { fatalError("cannot read \(name)") }
    while !input.isReadyForMoreMediaData { Thread.sleep(forTimeInterval: 0.002) }
    var buffer: CVPixelBuffer?
    CVPixelBufferPoolCreatePixelBuffer(nil, adaptor.pixelBufferPool!, &buffer)
    let pb = buffer!
    CVPixelBufferLockBaseAddress(pb, [])
    let ctx = CGContext(data: CVPixelBufferGetBaseAddress(pb), width: width, height: height, bitsPerComponent: 8,
                        bytesPerRow: CVPixelBufferGetBytesPerRow(pb), space: CGColorSpaceCreateDeviceRGB(),
                        bitmapInfo: CGImageAlphaInfo.noneSkipFirst.rawValue)!
    ctx.draw(cg, in: CGRect(x: 0, y: 0, width: width, height: height))
    CVPixelBufferUnlockBaseAddress(pb, [])
    adaptor.append(pb, withPresentationTime: CMTime(value: CMTimeValue(i), timescale: fps))
}
input.markAsFinished()
let done = DispatchSemaphore(value: 0)
writer.finishWriting { done.signal() }
done.wait()
guard writer.status == .completed else { fatalError("encoding failed: \(String(describing: writer.error))") }
let bytes = (try FileManager.default.attributesOfItem(atPath: out.path)[.size] as? Int) ?? 0
print(String(format: "%@: %d frames, %dx%d, %d fps, %.1f s, %.2f MB", out.lastPathComponent, names.count, width, height,
             fps, Double(names.count) / Double(fps), Double(bytes) / 1_000_000))
