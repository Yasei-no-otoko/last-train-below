//! Validate the same WGSL the browser consumes, with explicit resource bindings.
use naga::{back::{hlsl, spv}, front::wgsl, valid::{Capabilities, ValidationFlags, Validator}, ShaderStage};
use std::{env, fs, path::Path};
// Naga 31 emits ArrayStride even on workgroup arrays and Offsets on locals, disallowed
// by Vulkan without explicit workgroup-memory layout (VUID 10684).
// Only remove this decoration on types not reachable by an interface block.
fn portable_local_types(words: Vec<u32>) -> Vec<u32> {
    use std::collections::{BTreeSet, BTreeMap};
    let mut groups=BTreeSet::new();
    let mut external=BTreeSet::new();
    let mut edges=BTreeMap::<u32,Vec<u32>>::new();
    let mut ops=Vec::new();
    let mut i=5;
    while i<words.len(){
        let n=(words[i]>>16) as usize;
        assert!(n>0);
        let p=&words[i..i+n];
        match p[0]&65535 {
            28|29=>{edges.insert(p[1],vec![p[2]]);}, // array types
            30=>{edges.insert(p[1],p[2..].to_vec());}, // structure
            32=>{if matches!(p[2],4|6|7) { groups.insert(p[3]); }
                else if matches!(p[2],2|9|12){ external.insert(p[3]); }},
            _=>{}
        }
        ops.push(p);
        i+=n;
    }
    for roots in [&mut groups,&mut external] {
        let mut stack=roots.iter().copied().collect::<Vec<_>>();
        while let Some(id)=stack.pop() {
            if let Some(children)=edges.get(&id) {
                for &c in children { if roots.insert(c) {stack.push(c);} }
            }
        }
    }
    let mut output=words[..5].to_vec();
    for p in ops {
        if p.len()>2 && groups.contains(&p[1]) && !external.contains(&p[1]) && ((p[0]&65535==71 && p[2]==6) || (p[0]&65535==72 && matches!(p[3],4|5|7|35))) {continue;}
        output.extend_from_slice(p);
    }
    output
}
fn main() {
    let args: Vec<_> = env::args().collect();
    if args.len() < 3 { panic!("usage: below-shaderc module.wgsl outdir [entry ...]"); }
    let src = fs::read_to_string(&args[1]).unwrap();
    let out = Path::new(&args[2]);
    let module = wgsl::parse_str(&src).unwrap_or_else(|e|panic!("{}\n{}",args[1],e.emit_to_string(&src)));
    let info = Validator::new(ValidationFlags::all(),Capabilities::default()).validate(&module)
        .unwrap_or_else(|e|panic!("{}\n{}",args[1],e.emit_to_string(&src)));
    let mut spv_opts = spv::Options{lang_version:(1,5), fake_missing_bindings:false, force_loop_bounding:false, ..Default::default()};
    // NRI uses a negative-height viewport. Y is already correct.
    spv_opts.flags.remove(spv::WriterFlags::ADJUST_COORDINATE_SPACE);
    let mut dx_opts = hlsl::Options{shader_model:hlsl::ShaderModel::V6_6, fake_missing_bindings:false, restrict_indexing:false, force_loop_bounding:false, ..Default::default()};
    for (_, global) in module.global_variables.iter() {
        if let Some(rb) = global.binding {
            spv_opts.binding_map.insert(rb, spv::BindingInfo{descriptor_set:rb.group,binding:rb.binding,binding_array_size:None,external_texture:false});
            dx_opts.binding_map.insert(rb, hlsl::BindTarget {space: rb.group as u8,register:rb.binding,..Default::default()});
        }
    }
    for ep in &module.entry_points {
        let n=&ep.name;
        if args.len()>3 && !args[3..].contains(n) {continue}
        let pipeline=spv::PipelineOptions{shader_stage:ep.stage,entry_point:n.clone()};
        let words=spv::write_vec(&module,&info,&spv_opts,Some(&pipeline)).expect("emit SPIR-V");
        let bytes:Vec<u8>=portable_local_types(words).iter().flat_map(|w|w.to_le_bytes()).collect();
        fs::write(out.join(format!("{n}.spv")),bytes).unwrap();
        let mut code=String::new();
        let opt=hlsl::PipelineOptions{entry_point:Some((ep.stage,n.clone())),multisampled:false};
        let mut writer=hlsl::Writer::new(&mut code,&dx_opts,&opt);
        let meta=writer.write(&module,&info,None).expect("emit HLSL");
        let dx_name=meta.entry_point_names.iter().find_map(|s|s.as_ref().ok()).expect("HLSL missing name");
        let stage=match ep.stage {ShaderStage::Compute=>"cs",ShaderStage::Vertex=>"vs",ShaderStage::Fragment=>"ps",_=>panic!("unsupported stage")};
        fs::write(out.join(format!("{n}.hlsl")),code).unwrap();
        println!("{n} {stage} {dx_name}");
    }
}
