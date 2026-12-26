#pragma once
#include "native/graph.hpp"
namespace train {
inline void setup(Graph& g) {
    using F=TextureFormat;
    using D=DrawFlags;
    const int w=g.width,h=g.height,dx=(w+7)/8,dy=(h+7)/8;
    const int ss=g.light?1536:g.offline?4096:3072;
    const int cw=g.light?256:512;
    // Only offline film capture accepts multiple samples. Keep the tile
    // count in sync with fogCS and samplePrefix.
    const bool film=g.offline && g.samples>1;
    const int cell=film?8:10;
    const int fx=(w+cell-1)/cell, fy=(h+cell-1)/cell;
    g.buffer("frame",0,0,0);
    g.buffer("vertices",0,0,1);
    g.buffer("indices",0,0,2);
    g.buffer("school",0,0,3);
    g.buffer("past",0,0,4);
    auto batchName=[](int i){return std::string("draw")+std::to_string(i);};
    for(int i=0;i<12;++i)g.buffer(batchName(i),16,0,5,16*i);

    g.texture("letters",F::RGBA8,2048,1024,1,"rail.bin");
    g.texture("occluder",F::R16U,24,384,1,"ao-occluder.bin");
    g.texture("bent",F::RG8Snorm,256,256,1,"ao-bent.bin");
    g.texture("shadow",F::D32F,ss,ss);
    g.texture("depth",F::D32F,w,h);
    // A shutter sample has no temporal consumer of motion. Once filtered,
    // raw AO is dead too. Water stays live until the last glare composite.
    // The filtered AO must survive every OIT replay before finishCS writes
    // scene. Film accumulation keeps its own full-precision totals.
    const bool reuse=g.reuseFilmImages;
    const char* motion=reuse?"$resolved":"motion";
    const char* raw=reuse?"$resolved":"aoRaw";
    const char* water=reuse?"$resolved":"water";
    const char* ao=reuse?"scene":"ao";
    for(const char* name:{"direct","normal","indirect"})
        g.texture(name,F::RGBA16F,w,h);
    if(!reuse)for(const char* name:{"motion","aoRaw","ao","water"})
        g.texture(name,F::RGBA16F,w,h);
    g.texture("scene",F::RGBA16F,w,h);
    g.texture("packed",F::R32U,w,h,6);
    g.texture("caustics",F::RGBA16F,cw,cw);
    g.texture("probes",F::RGBA16F,256,32);
    g.texture("fog",F::RGBA16F,fx*8,fy*(film?12:4));
    g.texture("bloomA",F::RGBA16F,(w+1)/2,(h+1)/2);
    g.texture("bloomB",F::RGBA16F,(w+3)/4,(h+3)/4);
    g.texture("bloomC",F::RGBA16F,(w+7)/8,(h+7)/8);
    g.oitStorage();

    // Energy arriving at different depths, and opaque sun visibility.
    g.buffer("flux",16ull*cw*cw);
    g.clear("flux");
    g.compute("refractCS",{cb("frame"),write("flux")},cw/8,cw/4);
    g.compute("causticCS",{cb("frame"),write("caustics"),read("flux")},cw/8,cw/8);
    auto bindGeometry=[&](int i){
        return Bindings{cb("frame",0),cb(batchName(i),1),read("school",2),read("past",3),
                      read("letters",4),read("caustics",5),read("shadow",6),read("probes",7)};
    };
    for(int i=0;i<6;++i)if(sections[i].indexCount){
        D flags=D::DepthTest|D::DepthWrite;
        if(i==0)flags=flags|D::ClearDepth;
        g.indexed("shadowVS","shadowPS",{cb("frame"),cb(batchName(i)),read("school"),read("past")},{},
            "shadow",i,flags);
    }
    g.compute("probeCS",{cb("frame"),read("caustics"),read("shadow"),write("probes")},32,4);
    for(int i=0;i<6;++i)if(sections[i].indexCount){
        D flags=D::DepthTest|D::DepthWrite;
        if(i==0)flags=flags|D::ClearColor|D::ClearDepth;
        g.indexed("worldVS","worldPS",bindGeometry(i),{"direct","normal","indirect",motion},"depth",i,flags);
    }
    g.compute("aoPack",{cb("frame"),read("normal"),write("packed")},dx,dy);
    for(int i=1;i<6;++i)
        g.compute("aoMip",{read("packed",0,0,i-1),write("packed",1,0,i)},((w>>i)+7)/8,((h>>i)+7)/8);
    g.compute("aoMain",{cb("frame"),read("normal"),read("packed"),read("occluder"),read("bent"),write(raw)},(w+15)/16,(h+15)/16);
    g.compute("aoFilter",{read("normal"),read(raw),write(ao)},dx,dy);
    g.compute("fogCS",{cb("frame"),read("caustics"),read("shadow"),write("fog"),read("school")},(fx+7)/8,(fy+7)/8);

    g.beginOit();
    for(int i=6;i<12;++i)if(sections[i].indexCount){
        auto b=bindGeometry(i);
        b.insert(b.end(),{cb("oitParams",0,1),write("oitCounts",1,1),write("oitLayers",3,1),
                          write("oitScratch",4,1),write("oitStats",5,1)});
        g.indexed("layerVS","OitInsertPS",b,{},"depth",i,D::DepthTest);
    }
    g.compute("waterCS",{cb("frame"),read("direct"),read("normal"),read("indirect"),read(ao),read("fog"),write(water),
        cb("oitParams",0,1),write("oitCounts",1,1),write("oitOffsets",2,1),write("oitLayers",3,1),
        write("oitScratch",4,1),write("oitStats",5,1)},dx,dy);
    g.endOit();

    std::string source=water;
    if(!g.offline) {
        for(const char* name:{"resolved","history","idHistory","idNow"})g.texture(name,F::RGBA16F,w,h);
        g.compute("temporalCS",{cb("frame"),read("water"),read("normal"),read("motion"),read("history"),
                     read("idHistory"),write("resolved"),write("idNow")},dx,dy);
        g.copy("resolved","history");g.copy("idNow","idHistory"); source="resolved";
    }
    g.compute("glareCS",{read(source),write("bloomA")},(w+15)/16,(h+15)/16);
    g.compute("blurCS",{read("bloomA"),write("bloomB")},(w+31)/32,(h+31)/32);
    g.compute("blurCS",{read("bloomB"),write("bloomC")},(w+63)/64,(h+63)/64);
    g.compute("finishCS",{cb("frame"),read(source),read("bloomA"),read("bloomB"),read("bloomC"),write("scene")},dx,dy);
    if(!g.offline){
        g.texture("present",F::RGBA16F,w,h);
        g.compute("displayCS",{cb("frame"),read("scene"),write("present")},dx,dy);
    }
}
} // namespace train
