// ADR-0031/35. A small local OOXML writer for read-only evidence. No URLs are fetched.
// Store ZIP entries without compression: standard ZIP32 headers, UTF-8 names, no data descriptors.
type FilePart=[name:string,body:string]
const encoder=new TextEncoder()
function crc32(bytes:Uint8Array){
  let crc=-1
  for(const byte of bytes){
    crc^=byte
    for(let j=0;j<8;j++)crc=(crc>>>1)^((crc&1)?0xedb88320:0)
  }
  return ~crc>>>0
}
function header(...fields:number[]){
  const out=new Uint8Array(fields.length*2)
  const view=new DataView(out.buffer)
  fields.forEach((n,i)=>view.setUint16(i*2,n,true))
  return out
}
function pair(value:number){return [value&65535,value>>>16]}
function zip(files:FilePart[]){
  const parts:BlobPart[]=[],directory:BlobPart[]=[]
  let offset=0,size=0
  for(const [path,body] of files){
    const name=encoder.encode(path),data=encoder.encode(body)
    const common=[20,0x800,0,0,33,...pair(crc32(data)),...pair(data.length),...pair(data.length),name.length,0]
    const local=header(0x4b50,0x0403,...common)
    const central=header(0x4b50,0x0201,20,...common,0,0,0,0,0,...pair(offset))
    parts.push(local,name,data)
    directory.push(central,name)
    offset+=local.length+name.length+data.length
    size+=central.length+name.length
  }
  if(offset+size>=2**32)throw Error('文件过大，请缩小筛选范围。')
  return new Blob([...parts,...directory,header(0x4b50,0x0605,0,0,files.length,files.length,...pair(size),...pair(offset),0)],
    {type:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'})
}

const ns='http://schemas.openxmlformats.org/spreadsheetml/2006/main'
const rel='http://schemas.openxmlformats.org/officeDocument/2006/relationships'
const pkg='http://schemas.openxmlformats.org/package/2006/relationships'
const mime='application/vnd.openxmlformats-officedocument.spreadsheetml.'
const xml=(s:string)=>s.replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\ufffe\uffff]/g,'�')
  .replace(/_x[\da-f]{4}_/gi,v=>'_x005F_'+v.slice(1)).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;')
const colors=[
  ['213144','FFFFFF'],['FFFFFF','284566'],['137448','FFFFFF'],['1D55A5','FFF9D9'],
  ['974300','FFEDED'],['9A4000','FFEDD6'],['B4232B','F2F4F6'],['566371','F2F4F6']
]
const states=['','','原文','推断','未决','待复核','缺失']
function styles(){
  const count=colors.length
  const fonts=colors.map(([color],i)=>'<font>'+(i?'<b/>':'')+'<sz val="11"/><color rgb="FF'+color+'"/><name val="Calibri"/></font>')
  const fills=colors.map(([,color])=>'<fill><patternFill patternType="solid"><fgColor rgb="FF'+color+'"/><bgColor indexed="64"/></patternFill></fill>')
  const formats=Array.from({length:count*2},(_,i)=>{
    const index=i%count
    return '<xf numFmtId="0" fontId="'+(i>=count||index===1?index:0)+'" fillId="'+(index+2)+'" borderId="0" xfId="0" '+
      'applyFont="1" applyFill="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>'
  })
  return '<styleSheet xmlns="'+ns+'"><fonts count="'+count+'">'+fonts.join('')+'</fonts>'+
    '<fills count="'+(count+2)+'"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'+
    fills.join('')+'</fills><borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'+
    '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'+
    '<cellXfs count="'+formats.length+'">'+formats.join('')+'</cellXfs>'+
    '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>'
}

export type Sheet={name:string;widths:number[];columns:string[];rows:{values:(string|number)[];status?:string}[]}
const col=(i:number)=>String.fromCharCode(65+i)
function worksheet(sheet:Sheet){
  const range='A1:'+col(sheet.columns.length-1)+(sheet.rows.length+1)
  const widths=sheet.widths.map((width,i)=>'<col min="'+(i+1)+'" max="'+(i+1)+'" width="'+width+'" customWidth="1"/>')
  function row(values:(string|number)[],n:number,status?:string){
    const base=n===1?1:!status?0:states.includes(status)?states.indexOf(status):7
    const cells=values.map((value,i)=>{
      const emphasis=status&&(i===3||(status==='缺失'&&i===2))
      const start='<c r="'+col(i)+n+'" s="'+(emphasis?base+colors.length:base)+'"'
      if(typeof value==='number')return start+'><v>'+value+'</v></c>'
      if(value.length>32767)throw Error('明细超出 Excel 单元格长度限制，请调整筛选范围。')
      // Inline text, even when a user supplied excerpt begins with =, +, - or @.
      return start+' t="inlineStr"><is><t xml:space="preserve">'+xml(value)+'</t></is></c>'
    })
    return '<row r="'+n+'">'+cells.join('')+'</row>'
  }
  return '<worksheet xmlns="'+ns+'"><dimension ref="'+range+'"/><sheetViews><sheetView workbookViewId="0">'+
    '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'+
    '<cols>'+widths.join('')+'</cols><sheetData>'+row(sheet.columns,1)+sheet.rows.map((r,i)=>row(r.values,i+2,r.status)).join('')+
    '</sheetData><autoFilter ref="'+range+'"/></worksheet>'
}

function relationships(items:string[][]){
  return '<Relationships xmlns="'+pkg+'">'+items.map(([type,path],i)=>
    '<Relationship Id="rId'+(i+1)+'" Type="'+rel+'/'+type+'" Target="'+path+'"/>').join('')+'</Relationships>'
}
export function workbook(sheets:Sheet[]){
  const paths=sheets.map((_,i)=>'worksheets/sheet'+(i+1)+'.xml')
  const types=[['workbook.xml','sheet.main'],['styles.xml','styles'],...paths.map(path=>[path,'worksheet'])]
  const contents='<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'+
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'+
    '<Default Extension="xml" ContentType="application/xml"/>'+types.map(([path,type])=>
      '<Override PartName="/xl/'+path+'" ContentType="'+mime+type+'+xml"/>').join('')+'</Types>'
  const book='<workbook xmlns="'+ns+'" xmlns:r="'+rel+'"><bookViews><workbookView/></bookViews><sheets>'+
    sheets.map(({name},i)=>'<sheet name="'+xml(name)+'" sheetId="'+(i+1)+'" r:id="rId'+(i+1)+'"/>').join('')+'</sheets></workbook>'
  return zip([
    ['[Content_Types].xml',contents],['_rels/.rels',relationships([['officeDocument','xl/workbook.xml']])],
    ['xl/workbook.xml',book],['xl/styles.xml',styles()],
    ['xl/_rels/workbook.xml.rels',relationships([...paths.map(p=>['worksheet',p]),['styles','styles.xml']])],
    ...sheets.map((s,i):FilePart=>['xl/'+paths[i],worksheet(s)])
  ])
}
