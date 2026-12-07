/* The atlas packs front, left, back and a right skirt panel in 216 px columns.
 * Profile textures face right in bind space, like the walking rig. */
const roomNightwearAtlas = {
  dress: [0,208,472], bra: [480,208,172], briefs: [660,208,110],
}
const roomNightwearViews = {front: 0, left: 1, back: 2, right: 3}
const roomFittedNightwear = {
  frontDress: [0,0,-90,-178,194,447], frontUnderwear: [200,0,-56,-178,113,222],
  sideDress: [416,0,-62,-178,132,446], sideUnderwear: [319,0,-38,-178,91,220],
  leftDress: [685,0,-62,-178,132,446], looseDress: [821,0,0,0,102,256],
  frontHead: [554,0,223,18,124,135], sideHead: [554,140,281,30,106,124],
  arm: [200,229,0,0,42,199], leg: [248,229,0,0,64,257], stockings: [319,229,0,0,64,257],
  frontFoot: [622,272,-18,-33,35,34], sideFoot: [554,272,-17,-30,62,31],
}

function paintFittedPart(ctx, atlas, name) {
  const [sx,sy,x,y,w,h] = roomFittedNightwear[name]
  ctx.drawImage(atlas,sx,sy,w,h,x,y,w,h)
}
const roomNightwearFit = {
  front: {dress:[-93,-154,186,409],bra:[-53,-154,107,104],briefs:[-53,-23,106,64]},
  left: {dress:[-66,-153,119,408],bra:[-42,-153,77,103],briefs:[-35,-23,76,64]},
  back: {dress:[-93,-154,186,409],bra:[-53,-158,107,108],briefs:[-53,-23,106,64]},
  right: {dress:[-66,-153,119,408],bra:[-42,-153,77,103],briefs:[-35,-23,76,64]},
}

function roomNightwearView(pose, reflected = false) {
  if (pose.profile) return pose.facing < 0 ? 'left' : 'right'
  return pose.rear && !reflected ? 'back' : 'front'
}

function roomNightwearRegion(piece, view) {
  const [y,w,h] = roomNightwearAtlas[piece]
  const column = roomNightwearViews[view === 'right' && piece !== 'dress' ? 'left' : view]
  return [216*column,y,0,0,w,h]
}

function roomNightwearBounds(pose, view, piece) {
  const [x,y,w,h] = roomNightwearFit[view][piece]
  return [pose.bindPelvis.x+x,pose.bindPelvis.y+y,w,h]
}

function paintNightwearSkin(ctx, pose) {
  const {x,y} = pose.bindPelvis
  const outline = pose.profile
    ? [[-20,-164,8],[-23,-146,13],[-26,-131,18],[-28,-111,30],[-25,-90,31],
      [-23,-67,21],[-24,-41,16],[-29,-16,24],[-35,4,31],[-29,23,26],[-18,32,19]]
    : [[-15,-166,15],[-18,-151,18],[-37,-143,37],[-45,-135,44],[-41,-118,41],
      [-39,-96,39],[-34,-69,34],[-32,-45,32],[-40,-18,40],[-48,4,48],[-35,24,35],[-21,32,21]]
  const at = (dx,dy) => roomAxisPoint(pose.spine,objectPoint(x+dx,y+dy),pose.rear)
  const left = outline.map(([dx,dy])=>at(dx,dy))
  const right = outline.map(([,dy,dx])=>at(dx,dy)).reverse()
  const a = at(-41,-91), b = at(42,-91)
  const skin = ctx.createLinearGradient(a.x,a.y,b.x,b.y)
  skin.addColorStop(0,'#b8877f')
  skin.addColorStop(.45,'#e8c5b9')
  skin.addColorStop(1,'#ce9e93')
  ctx.fillStyle=skin
  ctx.beginPath()
  for (const {x,y} of [...left,...right]) ctx.lineTo(x,y)
  ctx.closePath()
  ctx.fill()
}

function roomNightwearLegPoint(pose, progress) {
  const centers = pose.trousers.map(({hip,knee,ankle}) => progress < .51
    ? objectBlend(hip,knee,progress/.51) : objectBlend(knee,ankle,(progress-.51)/.49))
  return objectBlend(centers[0],centers[1],.5)
}

function roomNightwearSkirtCenter(pose, x, y) {
  const belowHip = y - pose.bindPelvis.y
  const cloth = roomAxisPoint(pose.hem,objectPoint(x,y),pose.rear)
  if (belowHip <= 0) return cloth
  const progress = objectClamp(belowHip/(roomLegSize.thigh+roomLegSize.shin))
  const leg = roomNightwearLegPoint(pose,progress)
  const follow = objectEase(belowHip/110) * (.29 + .54*pose.seat + .13*pose.stride)
  return objectBlend(cloth,leg,follow)
}

function roomNightwearRows(pose, view, piece, axis, y, height, textureHeight) {
  const rows = roomSpineRows(axis,y,height)
  if (piece === 'dress') {
    const waist = pose.bindPelvis.y-y
    if (rows.every(row=>Math.abs(row-waist)>.01)) rows.push(waist)
    rows.sort((a,b)=>a-b)
  }
  if (view !== 'back' || piece === 'bra') {
    return {rows,texture:rows.map(row=>row*textureHeight/height)}
  }
  // Register the center of each painted keyhole to the same tail socket.
  const socket = pose.bindPelvis.y+4-y
  const targets = piece === 'dress' ? [0,height*.35,socket,height] : [0,socket,height]
  const samples = piece === 'dress' ? [0,.35,.458,1] : [0,.306,1]
  for (const row of targets.slice(1,-1)) {
    if (rows.every(value=>Math.abs(value-row)>.01)) rows.push(row)
  }
  rows.sort((a,b)=>a-b)
  return {rows,texture:rows.map(row=>{
    const [a,b,t] = roomMeshInterval(targets,row)
    return (samples[a]+(samples[b]-samples[a])*t)*textureHeight
  })}
}

function roomNightwearSkirtFrame(pose, x, bottom) {
  const y = pose.bindPelvis.y
  const hip = roomAxisPoint(pose.spine,objectPoint(x,y),pose.rear)
  const edge = roomAxisPoint(pose.spine,objectPoint(x+1,y),pose.rear)
  const across = clothAxis(hip,edge)
  const down = objectPoint(-across.y,across.x)
  const hem = roomNightwearSkirtCenter(pose,x,bottom)
  const projected = (hem.x-hip.x)*down.x+(hem.y-hip.y)*down.y
  const length = objectClamp(projected/(bottom-y),.54,1.03)
  return {hip,across,down,length}
}

function roomNightwearMesh(pose, view, piece, region, bounds) {
  const [x,y,w,h] = bounds || roomNightwearBounds(pose,view,piece)
  const [,,,,tw,th] = region
  const columns = [0,.25,.50,.75,1]
  const dress = piece === 'dress'
  const axis = dress ? pose.hem : pose.spine
  const {rows,texture} = roomNightwearRows(pose,view,piece,axis,y,h,th)
  const skirt = dress ? roomNightwearSkirtFrame(pose,x+w/2,y+h) : null
  const mirror = !pose.profile && view === 'front' && pose.facing < 0
  const vertices = rows.map(offset=>{
    const py = y+offset
    const drop = py-pose.bindPelvis.y
    if (!skirt || drop <= 0) {
      const shoulderTaper = pose.profile ? .09 : .21
      const wrap = bounds || piece === 'briefs' ? 1 : 1-shoulderTaper*(1-objectEase((offset-9)/64))
      return columns.map(u=>roomAxisPoint(pose.spine,
        objectPoint(x+w/2+(mirror ? .5-u : u-.5)*w*wrap,py),pose.rear))
    }
    const {hip,across,down,length} = skirt
    const cloth = roomNightwearSkirtCenter(pose,x+w/2,py)
    const shift = (cloth.x-hip.x)*across.x+(cloth.y-hip.y)*across.y
    // Slide the rows over the knees in the waist plane. Keeping their order
    // in that plane prevents the broad skirt from folding over itself.
    const center = objectPoint(hip.x+across.x*shift+down.x*drop*length,
      hip.y+across.y*shift+down.y*drop*length)
    return columns.map(u=>{
      const cross = (mirror ? .5-u : u-.5)*w
      return objectPoint(center.x+across.x*cross,center.y+across.y*cross)
    })
  })
  return { vertices,rows:texture,columns:columns.map(column=>column*tw) }
}

function paintFittedNightwear(ctx, atlas, pose, view, dress) {
  const name = dress && view === 'left' ? 'leftDress' : (pose.profile?'side':'front')+(dress?'Dress':'Underwear')
  const region = roomFittedNightwear[name]
  const [,,x,y,w,h] = region
  const bounds = [pose.bindPelvis.x+x,pose.bindPelvis.y+y,w,h]
  const {vertices,rows,columns} = roomNightwearMesh(pose,view,dress?'dress':'briefs',region,bounds)
  paintRoomGrid(ctx,atlas,region,vertices,rows,columns,.48)
}

function paintRoomWardrobeShirt(ctx, pose, amount) {
  const lower = pose.bindPelvis.y + 29
  const waist = pose.profile ? 29 : 38
  const chest = pose.profile ? 34 : 45
  const collar = pose.profile ? 17 : 19
  const fit = [[-collar,lower-208],[collar-4,lower-208],[chest,lower-182],[chest,lower-150],
    [waist,lower-74],[waist+8,lower],[0,lower+3],[-waist-6,lower],[-waist,lower-79],
    [-chest,lower-155],[-chest,lower-183]]
  const lift = (1-amount)*125
  const point = ([x,y])=>roomAxisPoint(pose.spine,objectPoint(pose.bindPelvis.x+x,y-lift),pose.rear)
  const a = point([-chest,lower-118]), b = point([chest,lower-118])
  const fabric = ctx.createLinearGradient(a.x,a.y,b.x,b.y)
  fabric.addColorStop(0,'#201f23')
  fabric.addColorStop(.62,'#454147')
  fabric.addColorStop(1,'#27262c')
  ctx.fillStyle=fabric
  ctx.strokeStyle='#807a78'
  ctx.lineWidth=1.2
  ctx.beginPath()
  for (const xy of fit) {
    const {x,y}=point(xy)
    ctx.lineTo(x,y)
  }
  ctx.closePath()
  ctx.fill()
  ctx.stroke()
  for (let i=0;i<4;i++) {
    const {x,y}=point([pose.profile?chest-8:4,lower-151+22*i])
    ctx.fillStyle='#c4bdb2'
    ctx.beginPath()
    ctx.arc(x,y,2.5,0,Math.PI*2)
    ctx.fill()
  }
}

function paintRoomNightwear(ctx, atlas, fitted, pose, reflected) {
  const view = roomNightwearView(pose,reflected)
  const layers = pose.wardrobeLayers
  const dress = layers?.dress ?? (pose.outfit === 'pajamas' ? 1 : 0)
  // The fitted portrait includes the neckline, armholes, waist and garment
  // in the same painted surface. Clothes in the hand use a separate texture.
  if (fitted && view !== 'back') {
    paintFittedNightwear(ctx,fitted,pose,view,dress >= .98)
    if (layers?.shirt > 0) paintRoomWardrobeShirt(ctx,pose,layers.shirt)
    if (dress >= .98 || dress === 0) return
  } else {
    paintNightwearSkin(ctx,pose)
    const underwear = dress >= .98 ? ['briefs'] : ['briefs','bra']
    for (const piece of underwear) {
      const region = roomNightwearRegion(piece,view)
      const {vertices,rows,columns} = roomNightwearMesh(pose,view,piece,region)
      paintRoomGrid(ctx,atlas,region,vertices,rows,columns,.5)
    }
    if (layers?.shirt > 0) paintRoomWardrobeShirt(ctx,pose,layers.shirt)
  }
  if (dress > 0) {
    const loose = fitted && dress < .98
    const region = loose ? roomFittedNightwear.looseDress : roomNightwearRegion('dress',view)
    const {vertices,rows,columns} = roomNightwearMesh(pose,view,'dress',region)
    ctx.save()
    if (dress < .98) ctx.translate(14*(1-dress),-147*(1-dress))
    paintRoomGrid(ctx,loose?fitted:atlas,region,vertices,rows,columns,.56)
    ctx.restore()
  }
}
