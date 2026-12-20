import Foundation
import PDFKit

guard CommandLine.arguments.count == 2,
      let document = PDFDocument(url: URL(fileURLWithPath: CommandLine.arguments[1])) else {
    exit(1)
}
let pages = (0..<document.pageCount).map { document.page(at: $0)?.string ?? "" }
let encoded = try JSONSerialization.data(withJSONObject: pages)
FileHandle.standardOutput.write(encoded)
