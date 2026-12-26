// The live Windows blit. All game and film textures stay free of typography.
@group(0) @binding(1) var stationImage: texture_2d<f32>;
@group(0) @binding(2) var ticketInk: texture_2d<f32>;
@group(0) @binding(3) var<uniform> feedback: vec4f; // seconds left on retry, mute, reserved

fn typeMask(p: vec2f, scale: f32) -> f32 {
    // Pre-filtered Barlow masks at 1x and 2x, sampled at pixel centres.
    let high = scale > 1.12;
    let uv = p * select(1., 2., high) + vec2f(select(0.,448.,high),0.) - vec2f(.5);
    let a = max(vec2i(floor(uv)),vec2i(0));
    let t = fract(uv);
    let left = textureLoad(ticketInk,a,0).x;
    let right = textureLoad(ticketInk,a+vec2i(1,0),0).x;
    let low = textureLoad(ticketInk,a+vec2i(0,1),0).x;
    let last = textureLoad(ticketInk,a+vec2i(1,1),0).x;
    return mix(mix(left,right,t.x),mix(low,last,t.x),t.y);
}

fn railBox(p: vec2f, halfSize: vec2f, radius: f32, scale: f32) -> f32 {
    let q = abs(p) - halfSize + vec2f(radius);
    let distance = length(max(q,vec2f(0.))) + min(max(q.x,q.y),0.) - radius;
    return clamp(.5 - distance*scale,0.,1.);
}

fn doorMark(q: vec2f, progress: f32, scale: f32) -> f32 {
    let p = vec2f(abs(q.x),q.y);
    let frame = railBox(q,vec2f(12.,11.),2.5,scale) - railBox(q,vec2f(10.5,9.5),1.,scale);
    let panel = railBox(p-vec2f(5.+6.*progress,0.),vec2f(3.9,7.9),.65,scale);
    let pane = railBox(p-vec2f(5.+6.*progress,-3.),vec2f(2.25,3.),.65,scale);
    return clamp(frame + panel - pane,0.,1.) * railBox(q,vec2f(12.,11.),2.5,scale);
}

@fragment fn nativeHudPS(@builtin(position) pixel: vec4f) -> @location(0) vec4f {
    let background = textureLoad(stationImage,vec2i(pixel.xy),0);
    let departure = f.time.z;
    if (f.modes.z > .5 || (departure >= -15.42 && departure <= 20.6)) {return background;}

    let size = f.lens.xy;
    let end = departure > 20.6;
    let scale = min(min(size.x/422.,size.y/166.),clamp(min(size.x/1920.,size.y/1080.),.875,3.));
    let margin = max(14.*scale, size.y*.065);
    let top = select(size.y - margin - 76.*scale, size.y*.5 - 152.*scale, end);
    let q = (pixel.xy - round(vec2f(size.x*.5 - 200.*scale,top))) / scale;
    if (abs(q.x-200.) > 366. || q.y < -66. || q.y > select(146.,218.,end)) {return background;}

    // SDR values are display encoded. Corresponding scRGB values stay below
    // the film's diffuse white and well below its underwater speculars.
    let hdr = f.modes.x > .5;
    let paper = select(vec3f(1.,.954,.852),vec3f(2.22,1.99,1.54),hdr);
    let amber = select(vec3f(1.,.708,.303),vec3f(2.35,1.08,.176),hdr);
    let rust = select(vec3f(1.,.503,.284),vec3f(2.35,.507,.154),hdr);
    let quiet = select(vec3f(.767,.882,.872),vec3f(.93,1.27,1.23),hdr);
    let night = select(vec3f(.012,.071,.106),vec3f(.002,.012,.022),hdr);
    let key = abs(q.x-66.) < 10. || abs(q.x-178.) < 10. || abs(q.x-275.) < 21.;
    let keyInk = select(quiet,amber,key);
    var col = background.rgb;
    var opacity = 1.;

    if (end) {
        opacity = smoothstep(20.6,21.9,departure);
        if (q.x >= 0. && q.x <= 400.) {
            if (q.y >= 94. && q.y < 122.) {
                col = mix(col,select(amber,rust,q.x>200.),typeMask(q+vec2f(0.,116.),scale));
            } else if (q.y >= 128. && q.y < 176.) {
                col = mix(col,paper,typeMask(q,scale));
            } else if (q.y >= 176. && q.y < 207.) {
                col = mix(col,keyInk,typeMask(q,scale));
            }
        }
    } else {
        opacity = 1. - smoothstep(-16.,-15.42,departure);
        let progress = clamp(f.extra.y,0.,1.);
        let retry = smoothstep(0.,.23,feedback.x) * (1.-smoothstep(1.52,1.72,feedback.x));
        let accent = mix(amber,rust,retry);
        // A soft shadow leaves the tile seams visible behind the instructions.
        let shadow = length(max(abs(q-vec2f(200.,36.))-vec2f(144.,17.),vec2f(0.))*vec2f(.62,1.));
        col = mix(col,night,.79*(1.-smoothstep(5.,83.,shadow)));
        if (q.x >= 0. && q.x <= 400.) {
            if (q.y >= 0. && q.y < 32.) {
                let label = typeMask(q,scale);
                if (q.x < 44.) {
                    col = mix(col,accent,railBox(q-vec2f(23.,16.),vec2f(16.,11.),2.,scale));
                    col = mix(col,night,label);
                } else if (q.x < 85.) {
                    col = mix(col,paper,doorMark(q-vec2f(63.,16.),progress,scale));
                } else {
                    var ink = label;
                    if (retry > 0.) {ink = mix(ink,typeMask(q+vec2f(0.,32.),scale),retry);}
                    col = mix(col,mix(paper,accent,retry),ink);
                }
            } else if (q.y >= 32. && q.y < 46.) {
                // The pair of doors and the rail open from the same centre.
                let track = vec2f(q.x-199.,q.y-39.);
                let bed = railBox(track,vec2f(192.,1.),1.,scale);
                let lit = railBox(track,vec2f(192.*progress,1.75),.75,scale);
                col = mix(col,quiet,.34*bed);
                col = mix(col,accent,lit*smoothstep(0.,.005,progress));
            } else if (q.y >= 47. && q.y < 78.) {
                let row = select(18.,50.,feedback.y>.5);
                col = mix(col,keyInk,typeMask(q+vec2f(0.,row),scale));
            }
        }
    }
    return vec4f(mix(background.rgb,col,opacity),background.a);
}
