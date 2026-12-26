// Giant kelp, reef, marine snow and the near-door wake. All radiance and
// pigments are scene-linear. No derivatives, textures or extra bindings.
fn ocHash(q:vec2f)->f32 {
    var p=fract(q.xyx*vec3f(.1031,.11369,.13787));
    p+=dot(p,p.yzx+19.19);
    return fract((p.x+p.y)*p.z);
}
fn ocNoise(q:vec2f)->f32 {
    let i=floor(q);
    let v=fract(q);
    let t=v*v*(3.-2.*v);
    return mix(mix(ocHash(i),ocHash(i+vec2f(1,0)),t.x),
               mix(ocHash(i+vec2f(0,1)),ocHash(i+vec2f(1)),t.x),t.y);
}
fn ocKelp(v:VertexIn,t:f32)->Surface {
    let h=max(0.,v.p.y-v.aux.w);
    let anchor=smoothstep(0.,4.4,h);
    // A travelling swell drives the entire plant, including gas bladders
    // and the bases of adjacent blades. World-space phase keeps joins closed.
    let a=dot(v.p,vec3f(.126,-.258,.204))+.556*t;
    let b=dot(v.p,vec3f(-.231,-.421,.17))+.307*t;
    let surge=anchor*(.26+.022*min(h,20.));
    let q=vec3f(.81*sin(a)+.28*cos(b),.093*cos(a),.40*cos(a)+.14*sin(b));
    var p=v.p+surge*q;
    let slope=surge*vec3f(-.209*cos(a)+.118*sin(b),0.,.103*sin(a)-.059*cos(b));
    var n=v.n-vec3f(0.,dot(slope,v.n),0.);
    if(v.aux.x==23.||v.aux.x==34.) {
        let u=v.uv.x;
        let s=v.uv.y;
        let phase=v.aux.y;
        let ripple=phase-.91*t+6.47*s+.67*sin(a);
        let flap=1.78*t+phase*2.23-9.4*s+u*.36;
        let tip=s*s*v.aux.z;
        p+=tip*vec3f(.118*sin(ripple),.085*cos(ripple)+.036*sin(flap),.081*cos(flap));
        n+=s*vec3f(.21*sin(flap),-.207*cos(ripple),.139*sin(ripple));
    }
    p.y=mix(p.y,v.p.y,.88*smoothstep(18.05,19.51,v.p.y));
    return Surface(p,normalize(n),v.uv,v.color,v.aux);
}

fn ocTrack(a:vec2f,b:vec2f,c:vec2f,d:vec2f,t:f32)->vec2f {
    let v=clamp(t,0.,1.)*3.;
    let s=clamp(v-min(2.,floor(v)),0.,1.);
    var left=a; var right=b; var prev=a; var next=c;
    if(v>=1.){prev=a;left=b;right=c;next=d;}
    if(v>=2.){prev=b;left=c;right=d;next=d;}
    let t2=s*s;
    return mix(left,right,t2*(3.-2.*s))+.5*s*(1.-s)*((1.-s)*(right-prev)-s*(next-left));
}
// Continue the door's pressure pulse in the upper water column. Symmetric
// rolls peel away from the jambs, then coast as the entrance settles.
fn ocRoll(xy:vec2f,stroke:f32,elapsed:f32)->vec2f {
    let arm=vec2f(.655,1.86);
    let left=xy-arm*vec2f(-1.,1.);
    let right=xy-arm;
    let a=exp(-2.64*dot(left,left));
    let b=exp(-2.64*dot(right,right));
    let angle=(a-b)*(.98*stroke+1.37*(1.-exp(-.76*elapsed)));
    let axis=vec2f(arm.x*(b-a)/max(.0001,a+b),arm.y);
    let q=xy-axis;
    return xy+q*(cos(angle)-1.)+vec2f(-q.y,q.x)*sin(angle);
}
fn ocAerosol(v:VertexIn,t:f32)->Surface {
    let was=abs(t-f.prevEye.w)<abs(t-f.eye.w);
    let eye=select(f.eye.xyz,f.prevEye.xyz,was);
    let rite=select(f.right.xyz,f.prevRight.xyz,was);
    let top=select(f.up.xyz,f.prevUp.xyz,was);
    let now=select(f.time,f.prevTime,was);
    var p=v.p;
    var color=v.color;
    if(v.aux.x==32.) {
        let phi=v.aux.w;
        let age=fract((v.p.y+t*v.aux.z)/13.8);
        let h=13.8*age;
        let wobble=3.23*t+phi;
        let drift=h*(.031+.017*sin(v.p.z+.5*t));
        p.y=h-.76;
        p.x+=drift+.044*sin(wobble)+.124*sin(.53*t-h+phi*.1);
        p.z+=.079*cos(.69*t+.45*h+phi)+.031*cos(wobble);
        let axis=normalize(eye-p);
        let horizontal=cross(top,axis);
        let u=normalize(select(horizontal,rite,dot(horizontal,horizontal)<.0000001));
        let w=cross(axis,u);
        let flatten=.94-.106*sin(2.41*t+phi);
        let n=u*v.n.x+w*(v.n.y/flatten)+axis*v.n.z;
        p+=v.aux.y*(u*v.n.x+w*(v.n.y*flatten)+axis*v.n.z);
        color.a=smoothstep(0.,.057,age)*(1.-smoothstep(.91,1.,age));
        return Surface(p,normalize(n),v.uv,color,v.aux);
    }
    var radius=v.aux.y;
    var phase=v.aux.w;
    let stroke=max(now.x,smoothstep(.65,1.,now.y));
    let elapsed=max(0.,now.z+16.)*now.y;
    let fade=1.-now.y*smoothstep(-13.5,-9.5,now.z);
    let radial=dot(v.uv,v.uv);
    // A slight pedestal covers fixed-point subpixel extrapolation at
    // raster edges, keeping the interpolated premultiplied alpha positive.
    var mask=select(.008,1.,radial<.5);
    if(v.aux.x==33.) {
        // Four equally spaced samples from the local, bounded Lanczos solve.
        phase=v.aux.y;
        radius=.00225+v.n.z*.823;
        let track=ocTrack(v.p.xy,v.n.xy,v.color.xy,v.color.zw,stroke);
        let pt=ocRoll(track,stroke,elapsed);
        let wave=.91*pt.x+1.36*pt.y+.93*t;
        let swept=sin(phase+.655*t+.95*pt.x);
        let optical=mix(v.aux.z,v.aux.w,stroke);
        p=vec3f(pt.x+.054*swept+.048*cos(wave),pt.y+.041*cos(phase+.82*t)+.064*sin(wave),
                v.p.z+.132*stroke*swept+.087*cos(wave));
        let seed=ocHash(v.p.xy*47.1);
        let salt=smoothstep(.48,.88,seed);
        let alpha=(.071+.36*stroke+.167*optical)*(.34+salt)*fade;
        let tint=select(vec3f(.109,.758,.825),vec3f(1.,.728,.372),phase<2.7);
        color=vec4f(mix(tint,vec3f(.717,.537,.315),optical),alpha);
    } else if(v.aux.z<0.) {
        let h=fract((v.p.y-t*v.aux.z)/3.8);
        let pt=ocRoll(vec2f(p.x,3.8*h),stroke,elapsed);
        p=vec3f(pt+.044*vec2f(sin(t*1.74+phase),cos(t*.8+phase)),p.z+.094*sin(t*.81+phase));
        color.a*=(.071+.929*stroke)*fade*smoothstep(.0,.08,h)*(1.-smoothstep(.83,1.,h));
        let glitter=pow(max(0.,dot(v.uv,vec2f(-.94,1.2))),5.);
        mask=select(.018,select(.41+glitter,.045,radial<.01),radial<.5);
    } else {
        let yaw=.36*t+phase+v.p.y;
        p+=vec3f(.26*sin(yaw)+.079*cos(.83*t+phase),
                 .119*sin(.47*t+phase)-.36*sin(.066*t+phase)*v.aux.z*32.,
                 .197*cos(yaw*.71+phase)+.082*sin(t*.63));
        color.a*=.51+.29*cos(phase+.98*t);
    }
    let distance=length(eye-p);
    let footprint=max(.00001,2.*distance*f.right.w/max(1.,f.lens.y));
    let size=max(radius,footprint*1.31);
    // Let the protagonists' wake clear the centre of the doorway.
    let window=1.-smoothstep(.54,.91,length((p.xy-vec2f(0.,1.93))*vec2f(.93,3.32)));
    color.a*=1.-.967*window*now.y*(1.-smoothstep(.17,.81,elapsed));
    color.a*=mask*smoothstep(.58,1.36,distance)*radius*radius/(size*size);
    p+=size*(rite*v.uv.x+top*v.uv.y);
    return Surface(p,normalize(eye-p),v.uv,color,v.aux);
}

// The distant humpback swims above the last bend. Its beat travels
// dorsoventrally down the stock. The paired flukes rotate together.
fn whaleRotate(q:vec2f,a:f32)->vec2f{
    return q*cos(a)+vec2f(-q.y,q.x)*sin(a);
}
fn whalePose(v:VertexIn,departure:f32)->Surface{
    let dt=departure-18.;
    let center=vec3f(-36.65,10.23,-35.25);
    // All triangles are degenerate until the animal is outside the right
    // edge of the shot. Use departure time in interactive and film modes.
    if(dt< -5. || dt>4.1){return Surface(center,v.n,v.uv,v.color,v.aux);}
    let phase=1.28177*dt+.28;
    var p=v.p;
    var n=v.n;
    if(abs(v.aux.y)==1.){
        let side=v.aux.y;
        let inset=vec2f(-.229,side*.679);
        let sweep=.094*side*sin(.84*dt+1.19*side);
        p=vec3f(p.x,inset+whaleRotate(p.yz-inset,sweep));
        n=vec3f(n.x,whaleRotate(n.yz,sweep));
    }else{
        let bend=-.086*sin(phase);
        let drive=-.224*sin(phase-.65);
        let foil=.28*cos(phase-.65)-.55*(bend+drive);
        let q=-v.p.x;
        let a=foil*smoothstep(4.99,5.64,q);
        let b=drive*smoothstep(2.27,3.97,q);
        let c=bend*smoothstep(-.2,1.7,q);
        let p1=vec2f(-5.38,0.);
        let p2=vec2f(-3.11,.17);
        let p3=vec2f(-.75,.04);
        var spine=p1+whaleRotate(p.xy-p1,a);
        spine=p2+whaleRotate(spine-p2,b);
        spine=p3+whaleRotate(spine-p3,c);
        p=vec3f(spine,p.z);
        n=vec3f(whaleRotate(n.xy,a+b+c),n.z);
    }
    let bank=.04+.125*sin(.61*dt+.94)+.26*smoothstep(2.,5.85,-v.p.x)*cos(.73*dt-1.26);
    let course=normalize(vec3f(-.386,.066,.920));
    let side=normalize(cross(course,vec3f(0,1,0)));
    let up=cross(side,course);
    let pose=mat3x3f(course,up,side);
    let motion=course*(.94*dt+.022*sin(phase));
    let pitch=.022*sin(phase+2.4);
    p=vec3f(p.x,whaleRotate(p.yz,bank));
    n=vec3f(n.x,whaleRotate(n.yz,bank));
    p=vec3f(whaleRotate(p.xy,pitch),p.z);
    n=vec3f(whaleRotate(n.xy,pitch),n.z);
    return Surface(center+motion+pose*p,pose*n,v.uv,v.color,v.aux);
}

fn oceanVertex(v:VertexIn,t:f32)->Surface {
    if(v.aux.x==37.){
        // Absolute time only distinguishes the previous transform for TAA.
        let past=abs(t-f.prevEye.w)<abs(t-f.eye.w);
        return whalePose(v,select(f.time.z,f.prevTime.z,past));
    }
    let k=v.aux.x;
    if((k>=22.&&k<=24.)||k==34.){return ocKelp(v,t);}
    if(k>=31.&&k<=33.){return ocAerosol(v,t);}
    var p=v.p;
    if(k==28.) {
        let phase=v.aux.y+dot(v.p,vec3f(2.6,3.41,4.12));
        p+=v.uv.y*v.uv.y*v.aux.z*vec3f(.155*sin(phase+t*1.23),.031*cos(t+phase),.094*cos(t*1.63+phase));
    }
    if(k==36.) {
        let flow=.63*t+v.aux.y+dot(v.p,vec3f(1.1,.95,1.7));
        p+=v.uv.y*v.uv.y*v.aux.z*vec3f(.31*sin(flow),-.068*cos(flow),.147*cos(flow*.77));
    }
    return Surface(p,v.n,v.uv,v.color,v.aux);
}

// A procedural environment for a single bubble. This path can run at
// vertices, including in the transparent capture pass. The scene under
// the centre stays visible through the sorted OIT layer.
fn ocReflection(dir:vec3f,light:vec3f)->vec3f {
    let sky=smoothstep(-.31,.96,dir.y);
    let window=smoothstep(.634,.705,dir.y);
    let sun=max(0.,dot(dir,light));
    let sheen=pow(sun,18.);
    let glint=pow(sun,249.);
    let ring=smoothstep(.38,.93,dir.y)*(1.-smoothstep(.56,.86,dir.y));
    return vec3f(.009,.022,.021)+sky*vec3f(.042,.215,.186)+
           window*vec3f(.56,.767,.647)+ring*vec3f(.019,.1,.094)+
           (.55*sheen+5.12*glint)*vec3f(1.,.863,.55);
}
fn ocBubble(s:Surface,view:vec3f,light:vec3f)->Material {
    let n=normalize(s.n);
    let ci=clamp(dot(view,n),0.,1.);
    let eta=1.335;
    let st2=eta*eta*(1.-ci*ci);
    let mirror=ocReflection(reflect(-view,n),light);
    var fresnel=1.;
    var transmission=vec3f(0.);
    var bend=0.;
    if(st2<1.) {
        let ct=sqrt(max(0.,1.-st2));
        let rs=(eta*ci-ct)/(eta*ci+ct);
        let rp=(ci-eta*ct)/(ci+eta*ct);
        let fr=.5*(rs*rs+rp*rp);
        fresnel=2.*fr/(1.+fr);
        // Trace water -> air, analytically intersect the inside of a unit
        // sphere, then refract air -> water at the far surface.
        let inner=refract(-view,n,eta);
        let exitN=normalize(n-2.*dot(n,inner)*inner);
        let outgoing=refract(inner,-exitN,1./eta);
        transmission=ocReflection(outgoing,light);
        bend=clamp(.76*(1.+dot(outgoing,view)),0.,1.);
    }
    let alpha=s.color.a*mix(.069+.285*bend,.902,fresnel);
    let glow=mix(transmission,mirror,fresnel)+.034*vec3f(.55,.8,.89);
    return Material(vec3f(.003,.007,.008),alpha,n,.068,.0,glow);
}

fn oceanMaterial(s:Surface,view:vec3f,t:f32)->Material {
    let k=round(s.aux.x);
    let light=normalize(f.light.xyz);
    if(k==32.){return ocBubble(s,view,light);}
    if(k==37.){
        let n=normalize(s.n);
        let sheen=smoothstep(.25,.89,dot(n,light))*pow(1.-min(1.,abs(dot(n,view))),2.5);
        return Material(s.color.rgb+vec3f(.028,.046,.055)*sheen,1.,n,.62,0.,vec3f(0.));
    }
    let nf=normalize(s.n);
    let n=select(-nf,nf,dot(view,nf)>0.);
    var albedo=s.color.rgb;
    var normal=n;
    var glow=vec3f(0.);
    var rough=.736;
    var metal=0.;
    if(k==31.||k==33.) {
        let back=pow(max(0.,dot(-view,light)),3.);
        let phase=select(s.aux.w,s.aux.y,k==33.);
        let glint=pow(max(0.,sin(t*(1.33+.42*cos(phase*5.))+phase*4.23)),7.);
        let sheen=select(.614,1.14,k==33.||s.aux.z<0.);
        glow=albedo*(.283+.952*back+sheen*(.32+1.84*glint));
        return Material(.29*albedo,s.color.a,n,.83,0.,glow);
    }
    let metres=length(s.p-f.eye.xyz);
    let px=metres*(2.*f.right.w/max(1.,f.lens.y));
    let detail=1.-smoothstep(.003,.036,px);
    if(k==23.||k==34.) {
        let u=s.uv.x;
        let v=s.uv.y;
        let seed=s.aux.y;
        let vein=abs(u);
        let width=vein*vein;
        let ripple=sin(v*19.1+seed);
        let fibers=sin(u*51.2+1.4*ripple+.64*sin(v*35.+seed));
        let micro=ocNoise(vec2f(u*19.,v*8.8)+seed);
        let fleck=ocNoise(vec2f(u*42.,v*38.)+seed);
        let furrow=sin(24.*u+1.3*sin(13.*v+seed)+.29*fibers+.91*micro);
        let lobe=.78+.24*sin(seed+1.1*micro);
        let senescent=smoothstep(.57,.871,.57*fleck+.43*micro);
        let pigment=.819+.397*micro+detail*(.036*fibers+.28*(fleck-.5));
        let rib=1.-smoothstep(.012,.098,vein);
        let rim=smoothstep(.764,.988,vein);
        let translucency=.319+.635*width;
        let facing=max(dot(-view,light),0.);
        let thru=pow(facing,1.55)*.8+max(0.,dot(-n,light))*.57;
        let amber=select(vec3f(1.,.619,.083),vec3f(1.,.293,.121),k==34.);
        albedo*=pigment*(.977+.028*furrow)*(1.-.39*senescent);
        albedo+=amber*(.079*rib+.097*rim);
        if(metres<8.) {
            // Pale, irregular islands of encrusting growth follow older blades.
            let local=s.uv*vec2f(11.,49.)+seed*1.32;
            let colonies=ocNoise(local+micro*.62);
            let pores=ocNoise(local*3.54);
            let spotted=smoothstep(.695,.87,.73*colonies+.27*pores)*detail;
            let pigmentAge=(1.-smoothstep(5.8,8.,metres))*smoothstep(.11,.87,v);
            albedo=mix(albedo,vec3f(.552,.407,.18),spotted*pigmentAge*.62);
            albedo*=mix(vec3f(1.),vec3f(1.12,.86,.71),pigmentAge*.71);
        }
        glow=amber*(.037+.51*thru)*translucency*(.68+.49*micro)*lobe;
        glow+=albedo*.068;
        let ridge=.082*furrow+detail*.025*fibers;
        normal=normalize(n+ridge*vec3f(.71,.52,.34));
        rough=.42+.18*micro-.059*rim;
    } else if(k==22.||k==24.) {
        let angle=atan2(nf.z,nf.x+.000001);
        let stripes=sin(5.*angle+3.*s.uv.y);
        let bloom=ocNoise(vec2f(4.71*sin(angle),s.uv.y*51.)+s.aux.y);
        let shade=.873+.054*stripes+.045*cos(s.p.y*15.7)+.167*bloom;
        albedo*=shade;
        if(metres<6.) {
            let grain=ocNoise(vec2f(15.2*cos(angle),s.uv.y*191.)+s.aux.y);
            let coat=(1.-smoothstep(4.,6.,metres))*smoothstep(.58,.84,.65*grain+.35*bloom);
            albedo+=vec3f(.113,.118,.044)*coat;
        }
        glow=albedo*(.076+.41*max(0.,dot(-n,light)));
        rough=select(.437,.266,k==24.);
    } else if(k==20.) {
        let q=s.p.xz;
        let bar=ocNoise(q*.319);
        let angle=q.x*4.43+q.y*12.83+sin(q.x*2.39+.8*q.y)+.47*sin(2.73*q.y-q.x*.96)+bar*6.17;
        let crest=sin(angle)+.29*cos(2.*angle);
        let bank=ocNoise(q*1.43);
        let grit=ocNoise(q*17.64);
        let pale=smoothstep(.734,.92,grit)*detail;
        albedo*=.628+.408*bank+.107*crest+.29*detail*(grit-.5)+.166*bar;
        albedo+=pale*vec3f(.165,.131,.089);
        normal=normalize(n+vec3f(.061,.0,.186)*cos(angle)*(.39+.61*bank)+detail*(grit-.5)*vec3f(.073,0.,.118));
        rough=.791;
    } else if(k==21.) {
        let q=s.p.xz+s.p.y*vec2f(.537,-.924);
        let shelf=ocNoise(q*1.35);
        let grain=ocNoise(q*6.17+shelf*.27);
        let flecks=ocNoise(q*28.63);
        let patches=ocNoise(q*2.71+vec2f(grain,shelf));
        let rind=smoothstep(.603,.791,.62*shelf+.38*grain);
        let algae=smoothstep(.41,.72,.49*patches+.33*grain+.18*flecks)*smoothstep(-.16,.53,n.y);
        let limestone=smoothstep(.55,.95,n.y)*(.13+.47*grain)*(1.-algae);
        let joint=abs(fract(s.p.y*1.76+shelf*.657+grain*.15)-.5);
        let crack=1.-smoothstep(.016,.051,joint);
        albedo=mix(albedo,albedo*vec3f(1.83,.57,.82),rind);
        albedo=mix(albedo,vec3f(.093,.139,.039)*(.53+flecks),algae*.79);
        albedo*=.693+.375*grain+.16*shelf+.43*detail*(flecks-.5)-.21*crack;
        albedo+=vec3f(.108,.089,.054)*limestone;
        normal=normalize(n+vec3f(grain-.5,detail*(flecks-.5),shelf-.5)*.239);
        rough=.728+.14*grain-.19*algae;
    } else {
        let mottling=ocNoise((s.p.xz+s.p.y*vec2f(.41,.93))*34.);
        albedo*=.82+.33*mottling;
        if(k==27.||k==28.) {
            glow=albedo*(.11+.199*s.uv.y+max(0.,dot(-n,light))*.239);
            rough=.391;
        }
        if(k==30.){albedo+=vec3f(.245,.178,.101)*smoothstep(.742,.893,mottling);}
        if(k==35.){rough=.649;albedo*=.78+.29*cos(s.uv.x*37.699);}
        if(k==36.){glow=albedo*s.uv.y*(.059+.24*max(0.,dot(-n,light)));}
    }
    return Material(albedo,s.color.a,normal,rough,metal,glow);
}
