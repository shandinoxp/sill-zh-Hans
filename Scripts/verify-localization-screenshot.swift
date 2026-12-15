import Foundation
import Vision

// The settings pane's localized Done button distinguishes it from the home and pairing screens.
let language = CommandLine.arguments[1]
let path = CommandLine.arguments[2]
let expected = language == "zh-Hans" ? "完成" : "Done"
let request = VNRecognizeTextRequest()
request.recognitionLevel = .accurate
request.recognitionLanguages = language == "zh-Hans" ? ["zh-Hans", "en-US"] : ["en-US"]
let handler = VNImageRequestHandler(url: URL(fileURLWithPath: path))
try handler.perform([request])
let lines = (request.results ?? []).map { $0.topCandidates(3).map(\.string) }
let found = lines.flatMap { $0 }.contains { line in
    let normalized = line.filter { !$0.isWhitespace }
    return expected == "Done"
        ? normalized.caseInsensitiveCompare(expected) == .orderedSame
        : normalized.contains(expected)
}
if !found {
    print("Expected settings button \(expected) in \(path). OCR read: \(lines.map { $0.first ?? "" })")
    exit(1)
}
print("Verified \(expected) in \(path)")
