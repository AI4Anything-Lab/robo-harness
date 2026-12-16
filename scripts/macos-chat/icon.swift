import AppKit
let directory=CommandLine.arguments[1]
try FileManager.default.createDirectory(atPath:directory,withIntermediateDirectories:true)
for size in [16,32,128,256,512] {
 for scale in [1,2] {
  let pixels=size*scale
  let image=NSImage(size:NSSize(width:pixels,height:pixels));image.lockFocus()
  NSColor(calibratedWhite:0.15,alpha:1).setFill()
  NSBezierPath(roundedRect:NSRect(x:Double(pixels)*0.08,y:Double(pixels)*0.08,width:Double(pixels)*0.84,height:Double(pixels)*0.84),xRadius:Double(pixels)*0.2,yRadius:Double(pixels)*0.2).fill()
  let font=NSFont.systemFont(ofSize:Double(pixels)*0.77,weight:.semibold)
  let attrs:[NSAttributedString.Key:Any]=[.font:font,.foregroundColor:NSColor.white]
  let text="r" as NSString
  let bounds=text.size(withAttributes:attrs)
  text.draw(at:NSPoint(x:(Double(pixels)-bounds.width)/2,y:(Double(pixels)-bounds.height)/2+Double(pixels)*0.03),withAttributes:attrs)
  image.unlockFocus()
  let data=NSBitmapImageRep(data:image.tiffRepresentation!)!.representation(using:.png,properties:[:])!
  let suffix=scale==2 ? "@2x" : ""
  try data.write(to:URL(fileURLWithPath:directory+"/icon_\(size)x\(size)\(suffix).png"))
 }
}
