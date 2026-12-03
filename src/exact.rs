//! Opt-in directed closure. No reverse list membership, shared-owner expansion,
//! prefix match or sanitized-key fallback. Existing closure modes are unchanged.
use std::collections::{HashMap, HashSet, VecDeque};

use quick_xml::{Reader, events::{Event, BytesStart}};
use crate::archive::{ArchiveIndex, Member, lookup_key};
use crate::error::{AppError, Result};
use crate::graph::{ClosureResult, PayloadProvider};
use crate::model::{Manifest, Package};
use crate::{payload, util};

#[derive(Debug, Clone)]
struct Ref {
    kind: &'static str,
    key: String,
    variant: Option<String>,
}

#[derive(Default)]
struct Record {
    refs: Vec<Ref>,
    assets: Vec<String>,
    variants: HashSet<String>,
    legacy_code: bool,
}

fn fail(s: impl Into<String>) -> AppError { AppError::message(s) }

fn attr(e: &BytesStart<'_>, name: &str) -> Result<Option<String>> {
    let mut result = None;
    for a in e.attributes() {
        let a = a.map_err(|e| fail(format!("Invalid XML attribute: {e}")))?;
        if a.key.local_name().as_ref().eq_ignore_ascii_case(name) {
            if result.is_some() { return Err(fail(format!("Duplicate XML attribute: {name}"))); }
            result = Some(a.normalized_value(quick_xml::XmlVersion::Explicit1_0)
                .map_err(|e| fail(format!("Invalid XML attribute value: {e}")))?.into_owned());
        }
    }
    Ok(result)
}

fn value(e: &BytesStart<'_>, name: &str) -> Result<Option<String>> {
    Ok(attr(e,name)?.map(|s| s.trim().to_string()).filter(|s| !s.is_empty()))
}

fn push_ref(r: &mut Record, kind: &'static str, key: String, variant: Option<String>) {
    r.refs.push(Ref{kind,key,variant});
}

fn visit(e: &BytesStart<'_>, tag: &str, stack: &[String], kind: &str, identity: &str,
         records: &mut usize, r: &mut Record) -> Result<()> {
    let (record_tag,id_attr) = match kind {
        "part" => ("part","P_ARTICLE_PARTNR"),
        "accessorylist" => ("accessorylist","P_PART_ACCESSORYLIST_NAME"),
        "accessoryplacement" => ("accessoryplacement","P_PART_ACCESSORYPLACEMENT_NAME"),
        "construction" => ("construction","P_PART_CONSTRUCTION_NAME"),
        "connectionpoints" => ("terminal","P_PART_TERMINAL_NAME"),
        _ => return Ok(()),
    };
    let is_record = tag == record_tag && (stack.is_empty() || (stack.len()==1 && stack[0]=="partsmanagement"));
    let in_record = stack.iter().any(|s| s == record_tag);
    if is_record {
        *records += 1;
        let declared = value(e,id_attr)?.ok_or_else(|| fail(format!("Missing {id_attr} for {identity}")))?;
        if declared.to_lowercase() != identity.to_lowercase() {
            return Err(fail(format!("Payload identity {declared} differs from package key {identity}")));
        }
    }
    if kind=="part" && (is_record || (in_record && tag=="variant")) {
        if tag=="variant" {
            if let Some(v)=value(e,"P_ARTICLE_VARIANT")? { r.variants.insert(v.to_lowercase()); }
        }
        for (prop,target) in [("P_ARTICLE_REF_CONSTRUCTION_NAME","construction"),("P_ARTICLE_REF_TERMINAL_NAME","connectionpoints")] {
            if let Some(v)=value(e,prop)? { push_ref(r,target,v,None); }
        }
        if value(e,"P_ARTICLE_ACCESSORYID")?.is_some() { r.legacy_code=true; }
        for a in e.attributes() {
            let a=a.map_err(|e| fail(format!("Invalid XML attribute: {e}")))?;
            let k=a.key.local_name().as_ref().to_ascii_uppercase();
            if !matches!(k.as_str(),"P_ARTICLE_MACRO"|"P_ARTICLE_GROUPSYMBOLMACRO"|"P_ARTICLE_PICTUREFILE") && !k.starts_with("P_ARTICLE_EXTERNAL_DOCUMENT_") { continue; }
            let v=a.normalized_value(quick_xml::XmlVersion::Explicit1_0).map_err(|e| fail(format!("Invalid resource XML attribute: {e}")))?;
            let v=if k.starts_with("P_ARTICLE_EXTERNAL_DOCUMENT_") {v.lines().next().unwrap_or("").trim()} else {v.trim()};
            if v.is_empty() || payload::is_external_uri(v) { continue; }
            if let Some(path)=payload::expand_md_variables(v) { r.assets.push(path); }
        }
    }
    if in_record && ((kind=="part" && matches!(tag,"accessoryposition"|"assemblyposition"|"moduleposition"))
                  || (kind=="accessorylist" && tag=="accessorylistposition")) {
        let target = if tag=="accessoryposition" {
            match value(e,"parttype")?.as_deref() {
                Some("1") => "part",
                Some("13") => "accessorylist",
                _ => return Err(fail(format!("Missing or unsupported accessoryposition parttype for {identity}"))),
            }
        } else { "part" };
        let key=value(e,"partnr")?.ok_or_else(|| fail(format!("Missing partnr in {tag} for {identity}")))?;
        let variant=if target=="part" {value(e,"variant")?} else {None};
        push_ref(r,target,key,variant);
        if let Some(p)=value(e,"placement")? { push_ref(r,"accessoryplacement",p,None); }
    }
    if in_record && kind=="part" && tag=="constructionposition" {
        if let Some(v)=value(e,"name")? {push_ref(r,"construction",v,None);}
    }
    Ok(())
}

fn read_record(xml: &str, kind: &str, identity: &str) -> Result<Record> {
    let mut r=Record::default();
    let mut reader=Reader::from_str(xml);
    let mut stack:Vec<String>=Vec::new();
    let (mut roots,mut records)=(0,0);
    loop {
        let event=reader.read_event()?;
        match event {
            Event::Start(ref e)|Event::Empty(ref e) => {
                if stack.is_empty() { roots+=1; }
                let tag=e.name().local_name().as_ref().to_ascii_lowercase();
                visit(e,&tag,&stack,kind,identity,&mut records,&mut r)?;
                if matches!(event,Event::Start(_)) {stack.push(tag);}
            }
            Event::End(_) => { if stack.pop().is_none() {return Err(fail("Unexpected closing tag"));} }
            Event::DocType(_) => return Err(fail("DTD is not allowed in exact dependency XML")),
            Event::Text(ref e) if stack.is_empty() && !e.as_ref().chars().all(|b| b.is_ascii_whitespace()) =>
                return Err(fail("Text outside XML root")),
            Event::Eof => break,
            _ => {}
        }
    }
    if roots!=1 || records!=1 || !stack.is_empty() {return Err(fail(format!("Expected one complete {kind} record in {identity}")));}
    Ok(r)
}

pub fn validate_members(members:&[Member])->Result<()> {
    let mut names=HashSet::new();
    for m in members {
        if util::is_unsafe_member_path(&m.exact_name) {return Err(fail(format!("Unsafe archive member {}",m.exact_name)));}
        if !names.insert(lookup_key(&m.path)) {return Err(fail(format!("Duplicate archive member {}",m.exact_name)));}
    }
    Ok(())
}

fn resolve(model:&Manifest, keys:&HashMap<String,Vec<usize>>, kind:&str,key:&str)->Result<usize>{
    let matches:Vec<_>=keys.get(&key.to_lowercase()).into_iter().flatten().copied()
        .filter(|&i| model.packages[i].package_type.eq_ignore_ascii_case(kind)).collect();
    match matches.as_slice(){
        [i]=>Ok(*i),
        []=>Err(fail(format!("Missing {kind}:{key}"))),
        _=>Err(fail(format!("Ambiguous {kind}:{key} ({} records)",matches.len()))),
    }
}

fn read_package(p:&Package,index:&ArchiveIndex,payloads:&dyn PayloadProvider)->Result<Record>{
    let kind=p.package_type.to_ascii_lowercase();
    let mut r=Record::default();
    let mut found=0;
    let mut paths=HashSet::new();
    for item in &p.items {
        let path=item.member_path();
        if util::is_unsafe_member_path(&item.locator) || util::is_unsafe_member_path(&path) {
            return Err(fail(format!("Unsafe item {path}")));
        }
        let Some((i,false))=index.try_resolve(&path) else {return Err(fail(format!("Missing or non-exact item {path}")));};
        if index.member(i).is_dir {return Err(fail(format!("Item is a directory: {path}")));}
        paths.insert(lookup_key(&path));
        if item.item_type.eq_ignore_ascii_case("partxml") && item.name.eq_ignore_ascii_case(&kind) {
            let text=payloads.payload(&path).ok_or_else(||fail(format!("Unreadable XML {path}")))?;
            let parsed=read_record(&text,&kind,&p.key)?;
            r.refs.extend(parsed.refs);r.assets.extend(parsed.assets);r.variants.extend(parsed.variants);
            r.legacy_code|=parsed.legacy_code;
            found+=1;
        }
    }
    if found==0 {return Err(fail(format!("Missing {kind} payload for {}",p.key)));}
    for path in &r.assets {
        if !paths.contains(&lookup_key(path)) {return Err(fail(format!("Resource not declared in {}: {path}",p.key)));}
    }
    Ok(r)
}

pub fn compute(model:&Manifest,index:&ArchiveIndex,seed:usize,payloads:&dyn PayloadProvider,keys:&HashMap<String,Vec<usize>>)->ClosureResult{
    let mut out=ClosureResult::default();
    let mut queue=VecDeque::from([seed]);
    let mut seen=HashSet::new();
    let mut variants:HashMap<usize,HashSet<String>>=HashMap::new();
    let mut requirements:Vec<(usize,String)>=Vec::new();
    while let Some(i)=queue.pop_front(){
        if !seen.insert(i){continue;}
        let p=&model.packages[i];
        if let Err(e)=resolve(model,keys,&p.package_type,&p.key) {out.errors.push(e.to_string());continue;}
        let record=match read_package(p,index,payloads){
            Ok(r)=>r,Err(e)=>{out.errors.push(format!("{}: {e}",p.key));continue;}
        };
        out.packages.push(i);
        out.items.extend((0..p.items.len()).map(|j|(i,j)));
        if record.legacy_code && !record.refs.iter().any(|x|matches!(x.kind,"part"|"accessorylist")){
            out.warnings.push(format!("{}: accessory code alone is not a verified dependency",p.key));
        }
        variants.insert(i,record.variants);
        for rf in record.refs {
            match resolve(model,keys,rf.kind,&rf.key){
                Ok(j)=>{
                    if let Some(v)=rf.variant{requirements.push((j,v));}
                    queue.push_back(j);
                }
                Err(e)=>out.errors.push(format!("{} -> {e}",p.key)),
            }
        }
    }
    for (i,v) in requirements{
        if !variants.get(&i).is_some_and(|vs|vs.contains(&v.to_lowercase())){
            out.errors.push(format!("Missing variant {v} in {}",model.packages[i].key));
        }
    }
    out.errors.sort();out.errors.dedup();out.warnings.sort();out.warnings.dedup();
    out
}

#[cfg(test)]
mod tests{
    use super::*;
    use std::sync::Arc;
    use crate::model::ItemRef;

    struct Payloads(HashMap<String,Arc<String>>);
    impl PayloadProvider for Payloads{
        fn payload(&self,p:&str)->Option<Arc<String>>{self.0.get(&lookup_key(p)).cloned()}
    }
    fn fixture(records:&[(&str,&str,&str)])->(Manifest,ArchiveIndex,Payloads,HashMap<String,Vec<usize>>){
        let mut m=Manifest{version:"2.0".into(),packages:vec![]};
        let mut members=vec![];let mut payloads=HashMap::new();let mut keys:HashMap<String,Vec<usize>>=HashMap::new();
        for (i,(kind,key,xml)) in records.iter().enumerate(){
            let item=ItemRef{item_type:"partxml".into(),name:(*kind).into(),locator:format!("{i}.xml")};
            let path=item.member_path();
            members.push(Member::new(&path,xml.len() as u64,false));
            payloads.insert(lookup_key(&path),Arc::new((*xml).into()));
            keys.entry(key.to_lowercase()).or_default().push(i);
            m.packages.push(Package{package_type:(*kind).into(),key:(*key).into(),name:(*key).into(),items:vec![item]});
        }
        (m,ArchiveIndex::new(members),Payloads(payloads),keys)
    }
    const A:&str=r#"<part P_ARTICLE_PARTNR="A" P_ARTICLE_REF_CONSTRUCTION_NAME="D1" P_ARTICLE_REF_TERMINAL_NAME="T1"><variant P_ARTICLE_VARIANT="1"/><accessoryposition parttype="13" partnr="L"/><accessoryposition parttype="1" partnr="B" variant="2" placement="P"/></part>"#;
    const B:&str=r#"<part P_ARTICLE_PARTNR="B"><variant P_ARTICLE_VARIANT="2"/><accessoryposition parttype="1" partnr="A" variant="1"/></part>"#;
    const C:&str=r#"<part P_ARTICLE_PARTNR="C"><variant P_ARTICLE_VARIANT="1"/></part>"#;
    const LIST:&str=r#"<accessorylist P_PART_ACCESSORYLIST_NAME="L"><accessorylistposition partnr="B" variant="2" placement="P"/></accessorylist>"#;
    #[test]
    fn directed_typed_closure_no_prefix_or_reverse_membership(){
        let (m,i,p,k)=fixture(&[
            ("part","A",A),("part","B",B),("part","C",C),("accessorylist","L",LIST),
            ("accessoryplacement","P",r#"<accessoryplacement P_PART_ACCESSORYPLACEMENT_NAME="P"/>"#),
            ("construction","D1",r#"<construction P_PART_CONSTRUCTION_NAME="D1"/>"#),
            ("connectionpoints","T1",r#"<terminal P_PART_TERMINAL_NAME="T1"/>"#),
            ("connectionpoints","T10",r#"<terminal P_PART_TERMINAL_NAME="T10"/>"#),
            ("accessorylist","UNRELATED",r#"<accessorylist P_PART_ACCESSORYLIST_NAME="UNRELATED"><accessorylistposition partnr="A"/><accessorylistposition partnr="C"/></accessorylist>"#),
            ("part","L",r#"<part P_ARTICLE_PARTNR="L"/>"#),
        ]);
        let r=compute(&m,&i,0,&p,&k);
        assert!(r.errors.is_empty(),"{:?}",r.errors);
        assert_eq!(r.packages.iter().copied().collect::<HashSet<_>>(),HashSet::from([0,1,3,4,5,6]));
        assert_eq!(compute(&m,&i,2,&p,&k).packages,vec![2]);
    }
    #[test]
    fn missing_variant_and_dependencies_block(){
        let (m,i,p,k)=fixture(&[("part","A",r#"<part P_ARTICLE_PARTNR="A"><accessoryposition parttype="1" partnr="B" variant="3" placement="MISSING"/></part>"#),("part","B",B)]);
        let r=compute(&m,&i,0,&p,&k);
        assert!(r.errors.iter().any(|s|s.contains("variant 3")));
        assert!(r.errors.iter().any(|s|s.contains("accessoryplacement:MISSING")));
    }
    #[test]
    fn duplicate_keys_are_not_guessed(){
        let (m,i,p,k)=fixture(&[("part","A",r#"<part P_ARTICLE_PARTNR="A"><accessoryposition parttype="1" partnr="B"/></part>"#),("part","B",B),("part","b",B)]);
        assert!(compute(&m,&i,0,&p,&k).errors.iter().any(|s|s.contains("Ambiguous")));
    }
    #[test]
    fn rejects_invalid_xml_and_dtd_and_wrong_identity(){
        for xml in [r#"<part P_ARTICLE_PARTNR="A">"#,r#"<!DOCTYPE part [<!ENTITY x "A">]><part P_ARTICLE_PARTNR="&x;"/>"#,r#"<part P_ARTICLE_PARTNR="B"/>"#]{
            assert!(read_record(xml,"part","A").is_err());
        }
    }
    #[test]
    fn exact_split_end_to_end_and_no_overwrite() {
        use crate::archive::{Backend, open_archive};
        use crate::archive::writer::{self, CopyEntry, EntrySource};
        use crate::graph::ClosureMode;
        use crate::split::{self, SplitOptions};

        let root=util::create_temp_dir("edzsplit-exact-test").unwrap();
        let source=root.join("source.edz");
        let out=root.join("out");
        let records=[
            ("part","A",A),("part","B",B),("part","C",C),
            ("accessorylist","L",LIST),
            ("accessoryplacement","P",r#"<accessoryplacement P_PART_ACCESSORYPLACEMENT_NAME="P"/>"#),
            ("construction","D1",r#"<construction P_PART_CONSTRUCTION_NAME="D1"/>"#),
            ("connectionpoints","T1",r#"<terminal P_PART_TERMINAL_NAME="T1"/>"#),
            ("connectionpoints","T10",r#"<terminal P_PART_TERMINAL_NAME="T10"/>"#),
        ];
        let (manifest,_,_,_)=fixture(&records);
        let mut entries:Vec<CopyEntry>=manifest.packages.iter().zip(records.iter())
            .map(|(p,(_,_,xml))| CopyEntry{
                key:p.items[0].member_path(),
                size:xml.len() as u64,
                source:EntrySource::Bytes(Arc::new(xml.as_bytes().to_vec())),
            }).collect();
        let xml=manifest.to_xml().unwrap().into_bytes();
        entries.push(CopyEntry{key:"manifest.xml".into(),size:xml.len() as u64,source:EntrySource::Bytes(Arc::new(xml))});
        writer::write_copy(&source,&entries,&|_:usize|->Result<Vec<u8>>{Err(fail("unexpected member read"))}).unwrap();
        let mut opts=SplitOptions::new(source.clone(),out.clone());
        opts.closure=ClosureMode::Exact;
        opts.only=vec!["A".into()];
        opts.verify_deep=true;
        let report=split::run(&opts).unwrap();
        assert_eq!(report.parts_written,1,"{:?}",report.failed);
        let dest=out.join("A.edz");
        assert!(!out.join("B.edz").exists());
        let before=util::sha256_file(&dest).unwrap();
        {
            let cache=root.join("read");
            std::fs::create_dir_all(&cache).unwrap();
            let arc=open_archive(&dest,Backend::Native,&cache,1).unwrap();
            let mf=arc.members().iter().find(|m|m.path=="manifest.xml").unwrap();
            let parsed=Manifest::parse_bytes(&arc.read(mf).unwrap()).unwrap();
            let keys=parsed.packages.iter().map(|p|p.key.as_str()).collect::<HashSet<_>>();
            assert_eq!(keys,HashSet::from(["A","B","L","P","D1","T1"]));
            let original=arc.members().iter().find(|m|m.path==manifest.packages[0].items[0].member_path()).unwrap();
            assert_eq!(arc.read(original).unwrap(),A.as_bytes());
        }
        assert!(split::run(&opts).is_err());
        assert_eq!(util::sha256_file(&dest).unwrap(),before);
        opts.out_dir=root.join("strict");
        opts.strict_part=true;
        assert!(split::run(&opts).is_err());
        std::fs::remove_dir_all(&root).unwrap();
    }

    #[test]
    fn duplicate_members_and_traversal_rejected(){
        assert!(validate_members(&[Member::new("../a",1,false)]).is_err());
        assert!(validate_members(&[Member::new("x/A",1,false),Member::new("x/a",1,false)]).is_err());
    }
}
