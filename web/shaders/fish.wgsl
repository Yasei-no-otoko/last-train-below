// Shared by the colour, depth and reprojection paths. All time-dependent
// movement travels with its instance, including the previous tail phase.
fn fishVertex(v: VertexIn, inst: FishInstance, index: u32, t: f32) -> Surface {
    let p = v.p;
    let u = 0.5 - p.x;
    let band = u32(inst.anim.w+.001);
    let juvenile = band==8u || band==9u;
    var height = .971+.078*inst.anim.z;
    if (juvenile) { height = select(1.17,1.28,band==9u); }
    if (band==10u) { height = 1.56; }
    if (band==12u || band==13u || band==15u) { height = 1.19; }
    let shape = vec3f(1.,height,select(1.,1.15,juvenile));

    // Travelling wave with a quiet head and a compliant peduncle. The inverse
    // transpose shear keeps the highlights travelling with the curved flank.
    let scale = inst.anim.y;
    let angle = inst.anim.x - 6.52*u;
    let reach = .0057 + .099*u*u;
    let swing = scale*reach*sin(angle);
    let slope = scale*(.198*u*sin(angle) - 6.52*reach*cos(angle));
    var at = p*shape + vec3f(0.,0.,swing);
    if (v.aux.x==11. && abs(p.z)>.016) {
        // Paired fins rotate about their attached edge, independently of the
        // caudal wave. Their engine phase is included in previous-frame poses.
        let sweep = .023*v.uv.y*sin(inst.anim.x*.47+1.6*v.uv.x);
        at+=vec3f(.23*sweep,.71*sweep,sign(p.z)*sweep);
    }
    if (juvenile && u > .10 && u < .30 && v.aux.x!=12.) {
        // The operculum lifts away from the flank as the pair holds still.
        let gill = smoothstep(.11,.19,u)*(1.-smoothstep(.21,.28,u));
        let inhale = .0027*(.53+.47*cos(t*5.92+inst.anim.z*7.));
        at.z += sign(at.z)*inhale*gill*(1.-smoothstep(.028,.076,abs(p.y)));
    }
    let norm = v.n / shape;
    let bent = norm + vec3f(norm.z*slope,0.,0.);

    let forward = inst.dir.xyz;
    let side = normalize(vec3f(-forward.z,0.,forward.x));
    let dorsum = cross(side,forward);
    let b = cos(inst.dir.w);
    let s = sin(inst.dir.w);
    let basis = mat3x3f(forward, b*dorsum+s*side, b*side-s*dorsum);
    var dye = vec3f(.714,.856,.898);
    switch (band) {
        case 1u: { dye=vec3f(.026,.093,.147); }
        case 2u: { dye=vec3f(.083,.621,.664); }
        case 3u: { dye=vec3f(.998,.606,.169); }
        case 4u: { dye=vec3f(.582,.854,.807); }
        case 5u: { dye=vec3f(.005,.018,.045); }
        case 6u: { dye=vec3f(.251,.394,.438); }
        case 7u: { dye=vec3f(.942,.853,.632); }
        case 8u: { dye=vec3f(1.,.137,.009); }
        case 9u: { dye=vec3f(1.,.262,.013); }
        case 10u: { dye=vec3f(.003,.012,.036); }
        case 11u: { dye=vec3f(.031,.157,.223); }
        case 12u: { dye=vec3f(.693,.858,.922); }
        case 13u: { dye=vec3f(1.,.682,.296); }
        case 14u: { dye=vec3f(.151,.304,.359); }
        case 15u: { dye=vec3f(.729,.931,.964); }
        default: {}
    }
    return Surface(inst.pos.xyz + (basis*at)*inst.pos.w, normalize(basis*bent), v.uv,
                   vec4f(dye,v.color.a), vec4f(v.aux.x,inst.anim.w,inst.anim.z,inst.pos.w));
}

fn fishInk(d: f32, width: f32, pixel: f32) -> f32 {
    return 1. - smoothstep(width - .49*pixel, width + .49*pixel, abs(d));
}

fn fishMaterial(s: Surface, view: vec3f, t: f32) -> Material {
    let part = u32(s.aux.x+.01);
    let band = u32(s.aux.y+.01);
    let juvenile = band==8u || band==9u;
    let seed = s.aux.z;
    let dye = s.color.rgb;
    let depth = max(.045,dot(s.p-f.eye.xyz,f.forward.xyz));
    let pixel = clamp(2.*depth*f.right.w / (f.lens.y*s.aux.w), .00035, .16);
    let detail = 1.-smoothstep(.004,.012,pixel);
    var n = normalize(s.n);
    let edge = clamp(1.-abs(dot(n,view)),0.,1.);
    if (band==5u || band==10u) {
        // Broad, low-contrast silhouettes in the shadow of the canopy. This
        // retains the real curved surface and depth for occlusion and focus.
        let dim = .66+.23*seed+.11*sin(s.p.x*2.+s.p.y*3.+t*.61);
        let rim = select(.003,.0004,band==10u)*edge;
        let blue = vec3f(.0002,.0018,.0081)*dim + vec3f(.24,.60,1.)*rim;
        return Material(dye*dim,s.color.a,n,.96,.96,blue);
    }
    let variation = .82+.28*seed;
    let flicker = .89+.11*sin(2.13*t+s.p.x*1.14+s.p.y*2.84+seed);
    let signal = clamp(s.aux.y-f32(band),0.,.85);
    let running = smoothstep(-.53,1.25,f.time.z);
    var radiance = vec3f(0.);
    switch (band) {
        case 2u: { radiance=vec3f(.035,.455,.526); }
        case 3u: { radiance=vec3f(2.66,1.15,.134); }
        case 4u: { radiance=vec3f(.164,.439,.375); }
        case 7u: { radiance=vec3f(3.69,3.09,1.78); }
        case 8u,9u: {
            // The train clock is relative to departure, so both playback
            // modes put the final crimson flash at the same instant.
            let beat = f.time.z-16.;
            let pulse = .86+.14*cos(beat*TAU*.82);
            let wink = exp(-18.*beat*beat);
            let red = vec3f(1.,.0015,.0075)*(6.+13.*smoothstep(5.,16.,f.time.z))*(pulse+1.73*wink);
            let amber = (dye*vec3f(1.,.82,.47)+vec3f(.327,.021,.001))*select(1.56,1.87,band==9u);
            radiance=mix(amber,red,running);
        }
        case 12u: { radiance=vec3f(.272,.483,.56); }
        case 13u: { radiance=vec3f(2.243,1.148,.294); }
        case 14u: { radiance=vec3f(.036,.104,.132); }
        case 15u: { radiance=vec3f(.607,.928,.998); }
        default: {}
    }
    let ivory=(band==12u||band==15u||band==4u||band==2u);
    let stripe=select(select(.59,.247,ivory),1.15,band==13u || band==3u);
    radiance*=select(variation*flicker*stripe,mix(flicker*.98,1.,running),juvenile);

    if (part==12u) {
        // Black pupil, a brass iris and a glint on the cornea.
        let listening = f.time.y*(1.-smoothstep(-15.32,-14.15,f.time.z));
        let gaze = select(vec2f(0.),vec2f(.136,.026)*listening,juvenile);
        let iris = length(s.uv-gaze);
        let edgeAA = clamp(pixel*18.,.022,.30);
        let ring = fishInk(iris-.756,.137,edgeAA);
        let limbus = fishInk(iris-.571,.033,edgeAA);
        let glint = fishInk(length(s.uv-.52*gaze-vec2f(.155,.277)),select(.141,.181,juvenile),edgeAA);
        let fleck = fishInk(length(s.uv-vec2f(.421,.134)),.048,edgeAA);
        let gold = select(vec3f(.472,.678,.622),vec3f(.991,.627,.149),juvenile);
        let stria = .81+.17*detail*sin(42.*atan2(s.uv.y+.0001,s.uv.x+.0001));
        let pupil = vec3f(.002,.006,.009)+vec3f(.044,.085,.096)*smoothstep(.018,.62,s.uv.y);
        let pearl = select(vec3f(.004,.004,.004),vec3f(.104,.294,.273),band==9u)*ring*(1.-running);
        return Material(pupil+gold*(stria*ring+.41*limbus),1.,n,.096,.23,
                        vec3f(.814,1.,1.048)*(3.81*glint+1.2*fleck)+radiance*(.32*ring)+pearl);
    }
    if (part==13u || part==14u) {
        let ridge = smoothstep(.14,.86,s.uv.y-select(0.,2.,s.uv.y>1.5));
        let fold = select(.075,.462,s.uv.y>1.5);
        let colour = mix(dye*fold,dye*1.24,ridge);
        return Material(colour,1.,n,.23,.43,radiance*(fold+.37*ridge));
    }
    if (part==11u) {
        let v = s.uv.x;
        let r = s.uv.y;
        let ribs = detail*fishInk(fract(v*9.+.5)-.5,.103,clamp(pixel*55.,.09,.56));
        let spine = fishInk(v,.055,.018+pixel*7.);
        let rim = fishInk(r-.97,.038,.018+pixel*5.);
        let through = pow(abs(dot(view,f.light.xyz)),4.);
        let fin = dye*(.44+.37*spine+.44*ribs)+vec3f(.035,.052,.056)*rim;
        let alpha = select(1.,clamp(.32+.26*(1.-r)+.25*ribs+.28*spine+.22*rim,.17,.90),s.color.a<.98);
        return Material(fin,alpha,n,.395,.14,radiance*(.19+.61*rim+.49*spine+.25*ribs)+dye*.118*through);
    }

    let u = s.uv.x;
    let h = s.uv.y;
    let dorsal = smoothstep(.014,.084,h+.009*u);
    let belly = 1.-smoothstep(-.085,-.005,h);
    let mantle = select(vec3f(.130,.304,.421),vec3f(.401,.174,.114),juvenile);
    let milk = select(vec3f(.988,1.056,1.014),vec3f(1.054,1.92,5.16),juvenile);
    var albedo = dye*variation*mix(mix(vec3f(1.),milk,belly),mantle,dorsal);
    var glow = radiance*(1.-.51*dorsal+.09*belly);
    let flank = smoothstep(.164,.260,u)*(1.-smoothstep(.702,.815,u));
    let line = fishInk(h-.017+.017*u,.0032,pixel)*flank;
    let opal = vec3f(.671,.794,.832)+vec3f(.205,.164,.133)*
               cos(vec3f(.4,2.34,4.65)+vec3f(seed*2.44+edge*5.+h*8.));
    let flash = pow(max(0.,dot(n,normalize(view+f.light.xyz+vec3f(.00001)))),28.);
    if (!juvenile) {
        albedo*=mix(vec3f(1.),opal*1.24,.69*flank);
        albedo+=dye*line*.72;
        glow+=dye*(.002+.014*line+.134*flash);
        glow+=signal*dye*vec3f(.184,.363,.292)*(.65+line+.45*flash);
    } else {
        // Amber guanine platelets reflect along a narrow curved band.
        let keel = h-.009+.018*u;
        let hot = exp(-840.*keel*keel);
        let chin = 1.-smoothstep(.015,.067,length(vec2f((u-.151)*.68,h+.026)));
        let key = max(0.,dot(n,normalize(vec3f(-.29,.89,.24))));
        let core = (1.-.81*edge)*(.27+.65*hot);
        let ember = core*(.28+.54*key)+.038+.068*belly;
        // Translucent red at grazing angles, a cooler reflection of the
        // canopy along the curved shoulder, and sunlit scales near the head.
        let gloss = pow(max(0.,dot(n,normalize(view+vec3f(-.38,.91,.14)))),24.);
        let glancing = pow(max(0.,dot(n,normalize(view+vec3f(.35,.65,-.57)))),13.);
        let caudal = smoothstep(.56,.83,u);
        let quiet = 1.-running;
        let warmEdge = radiance*vec3f(1.32,.92,.88)*edge*edge*(.58+.38*key);
        let glisten = vec3f(.93,.87,.62)*gloss*(.53+.24*flash)+vec3f(.33,.60,.68)*glancing*.78;
        let lit = (vec3f(.80,.48,.105)*key+vec3f(.17,.026,.010))*hot;
        let corona = vec3f(.97,.24,.055)*smoothstep(.53,.82,edge)*(.54+.43*key);
        albedo+=line*vec3f(.338,.196,.053)+chin*vec3f(.19,.193,.066);
        let cheek = length(vec2f((u-.161)*.84,h+.016));
        let tear = fishInk(cheek-.024,.004,pixel)*smoothstep(.018,.032,-h);
        let crescent = fishInk(u-.649+5.*h*h,.009,pixel)*smoothstep(.016,.049,h);
        let accent = select(crescent,tear,band==9u);
        let warm = line*vec3f(1.58,.81,.251)+vec3f(.148,.118,.077)*(belly*belly+.82*chin);
        let response = warmEdge+corona+glisten+lit+warm+vec3f(.93,.64,.32)*accent;
        glow=glow*mix(ember,1.,signal)+(response+caudal*.18*radiance)*quiet;
        albedo=mix(albedo,vec3f(.44,.002,.008),running);
    }
    // Overlapping staggered arcs and the row of dark dorsolateral spots.
    // Footprint filtering works in both opaque and transparent pipelines.
    if (pixel<.024) {
        let row = h*66.+.32*sin(u*14.2);
        let v = fract(row)-.5;
        let q = (u-.187)*54.+.5*floor(row)+1.26*v*v;
        let facets = fract(floor(q)*.7548777+floor(row)*.5698403+seed);
        let lip = fishInk(fract(q)-.5,.072,clamp(pixel*37.,.074,.56))*detail*flank;
        let sheen = fishInk(fract(q+.185)-.5,.084,clamp(pixel*37.,.069,.56))*detail*flank;
        let spotUV = vec2f(fract((u-.239)*20.)-.5,(h-.038+.029*u)*20.);
        let spots = fishInk(length(spotUV),.167,clamp(pixel*18.,.05,.40))*flank;
        let sparks = sheen*smoothstep(.78,.974,facets)*(.54+.46*cos(dot(n,view)*33.+facets*18.));
        albedo*=1.-.282*lip+.32*sheen-.558*spots+.27*(facets-.5)*flank*detail;
        glow*=1.-.35*lip-.47*spots;
        glow+=vec3f(.72,.782,.565)*sparks*select(.53,1.-running,juvenile);
        if (juvenile) {
            let leaf = .085*flank*detail*(facets-.5);
            n=normalize(n+vec3f(leaf,.22*v*(lip+sheen)+leaf,0.));
            let mirror = max(0.,dot(n,normalize(view+vec3f(-.29,.85,.32))));
            glow+=vec3f(1.12,.88,.51)*pow(mirror,69.)*sheen*(1.-running);
        } else {
            n=normalize(n+vec3f(0.,.183*v*(lip+sheen),0.));
        }
    }
    // Far fish keep a readable eye even after the separate cornea drops out.
    let eye = length(vec2f(u-.115,h-.021));
    let pupil = fishInk(eye,.0175,pixel);
    let iris = fishInk(eye-.021,.005,pixel);
    let g = (h+.008)*12.6;
    let seam = fishInk(u-.218+.031*g*g+.155*h,.0031,pixel)*(1.-smoothstep(.66,.98,abs(g)));
    albedo=mix(albedo,vec3f(.008,.015,.019),pupil);
    albedo+=dye*iris*.32;
    albedo*=1.-seam*.46;
    glow*=1.-pupil*.97-seam*.37;
    let roughness = clamp(.246+.123*pixel*12.+.051*seed-.092*line,.18,.55);
    return Material(albedo,1.,n,roughness,select(.49,.21,juvenile),glow);
}
