#!/usr/bin/python3 -IB
"""Use the vendor UI and complete the Chinese first-use caution."""
# The exporter uses multiprocessing with spawn. Never start another GUI when
# the worker imports this file as __mp_main__.
def main():
    import sys
    # The packaged application resolves its Chinese catalog relative to its original entry.
    sys.argv[0]='/usr/bin/pdfarranger'
    from pdfarranger import pdfarranger as ui
    original=ui._
    messages={
        "Note":"整理 PDF 前请留意",
        "Saving failed":"PDF 保存失败",
        "Saving produced some warnings":"已保存，有信息需要你留意",
        "Despite the warnings the document(s) should have no visible issues.":"请复核导出文件中的页面、书签和文档属性。",
        "Note the limitations:":"裁剪或隐藏内容后，原始内容仍在 PDF 文件中。",
        "Cropping/hiding does not remove any content from the PDF file, it only hides it.":"如需遮盖敏感信息，请使用专用的永久涂黑功能。",
        "Outlines and links can be preserved only in certain cases.":"书签和链接仅在某些情况下可以保留。",
        "For more info see":"详情请参阅",
        "User Manual":"使用手册",
        "Do not show this dialog again.":"不再显示此提示",
        "_OK":"知道了",
    }
    ui._=lambda s:messages.get(s,original(s))
    # Display the original dialog and retain all warnings. Translate only this
    # recognized metadata conversion message, including its original field and value.
    if hasattr(ui.PdfArranger,"save_warning_dialog"):
        show=ui.PdfArranger.save_warning_dialog
        def warning(self,text):
            if isinstance(text,str):
                for k in ("/False","/True","/Unknown"):
                    label=f"""The metadata field /Trapped with value 'pikepdf.Name("{k}")' has no XMP equivalent, so it was discarded"""
                    text=text.replace(label,f"XMP 文档属性没有对应的 /Trapped 字段，导出时已略去原值 {k}。")
            return show(self,text)
        ui.PdfArranger.save_warning_dialog=warning
    return ui.main()

if __name__=="__main__":
    raise SystemExit(main())
