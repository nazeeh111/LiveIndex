import Foundation
import NaturalLanguage
import PDFKit
import Vision

private let sentence = NLEmbedding.sentenceEmbedding(for: .english)
@_cdecl("li_dimension") public func li_dimension() -> Int32 {
    Int32(sentence?.dimension ?? 0)
}
@_cdecl("li_revision") public func li_revision() -> Int32 {
    Int32(sentence?.revision ?? 0)
}
@_cdecl("li_vector") public func li_vector(_ c: UnsafePointer<CChar>, _ out: UnsafeMutablePointer<Float>) -> Int32 {
    return autoreleasepool {
        guard let v = sentence?.vector(for: String(cString: c)) else { return -1 }
        for (i, value) in v.enumerated() { out[i] = Float(value) }
        return 0
    }
}

private struct Fragment: Codable {
    let text: String
    let page: Int
    let box: [Double]?
}
private struct Output: Codable {
    var fragments = [Fragment]()
    var issues = [String]()
}
private func recognize(_ image: CGImage, _ page: Int, _ out: inout Output) {
    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    request.usesLanguageCorrection = false
    do {
        try VNImageRequestHandler(cgImage: image, options: [:]).perform([request])
        for match in request.results ?? [] {
            guard let candidate = match.topCandidates(1).first else { continue }
            let b = match.boundingBox.intersection(CGRect(x: 0, y: 0, width: 1, height: 1))
            if b.isEmpty || candidate.string.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty { continue }
            out.fragments.append(Fragment(text: candidate.string, page: page,
                                          box: [b.minX, 1 - b.maxY, b.width, b.height]))
        }
    } catch {
        out.issues.append("page \(page) OCR failed")
    }
}
private func extractPDF(_ data: Data, _ out: inout Output) {
    guard let pdf = PDFDocument(data: data), !pdf.isLocked, pdf.pageCount > 0 else {
        out.issues.append("PDF unreadable, empty or locked")
        return
    }
    for index in 0..<pdf.pageCount {
        autoreleasepool {
            let n = index + 1
            guard let page = pdf.page(at: index) else {
                out.issues.append("page \(n) unreadable")
                return
            }
            let start = out.fragments.count
            let box = page.bounds(for: .cropBox)
            guard box.width > 0, box.height > 0, box.width.isFinite, box.height.isFinite else {
                out.issues.append("page \(n) invalid size")
                return
            }
            let native = page.string ?? ""
            let longest = max(box.width, box.height)
            let scale = min(3.0, 2400 / longest)
            let thumb = page.thumbnail(of: CGSize(width: box.width * scale, height: box.height * scale),
                                       for: .cropBox)
            if let image = thumb.cgImage(forProposedRect: nil, context: nil, hints: nil) {
                recognize(image, n, &out)
            } else {
                out.issues.append("page \(n) could not render")
            }
            // Preserve searchable symbols and embedded text that inaccurate OCR would lose.
            if !native.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                out.fragments.append(Fragment(text: native, page: n, box: nil))
            }
            if start == out.fragments.count { out.issues.append("page \(n) no text recognized") }
        }
    }
}
@_cdecl("li_extract") public func li_extract(_ bytes: UnsafePointer<UInt8>, _ count: Int,
                                            _ pdf: Int32) -> UnsafeMutablePointer<CChar>? {
    return autoreleasepool {
        var out = Output()
        let data = Data(bytes: bytes, count: count)
        if pdf == 1 {
            extractPDF(data, &out)
        } else if let src = CGImageSourceCreateWithData(data as CFData, nil) {
            for i in 0..<CGImageSourceGetCount(src) {
                let start = out.fragments.count
                let options: [CFString: Any] = [kCGImageSourceCreateThumbnailFromImageAlways: true,
                    kCGImageSourceCreateThumbnailWithTransform: true, kCGImageSourceThumbnailMaxPixelSize: 2800]
                if let image = CGImageSourceCreateThumbnailAtIndex(src, i, options as CFDictionary) {
                    recognize(image, i + 1, &out)
                }
                if start == out.fragments.count { out.issues.append("image \(i+1) no text recognized") }
            }
        } else { out.issues.append("unreadable image") }
        guard let encoded = try? JSONEncoder().encode(out),
              let result = String(data: encoded, encoding: .utf8) else { return nil }
        return strdup(result)
    }
}
@_cdecl("li_free") public func li_free(_ value: UnsafeMutableRawPointer) { free(value) }
