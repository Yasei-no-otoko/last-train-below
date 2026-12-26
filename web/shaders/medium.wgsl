// Optical depth is additive. Two attenuation bands per primary approximate
// broad Pacific daylight through a coastal-water response, rather than tinting
// the already fogged image. Coefficients below are art-directed, in 1/m.
const FAR_WATER = 76.;
fn seaT(d:f32)->vec3f{
    return mix(exp(-vec3f(.088,.040,.037)*d),exp(-vec3f(.176,.073,.076)*d),vec3f(.53,.39,.46));
}
fn fogCoord(p:vec2i,z:i32,dims:vec2i)->vec2i {
    return p + dims*vec2i(z%8,z/8);
}
