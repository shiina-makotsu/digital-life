/* The atlas packs front, left, back and a right skirt panel in 216 px columns.
 * Profile textures face right in bind space, like the walking rig. */
const roomNightwearAtlas = {
  dress: [0,208,472], bra: [480,208,172], briefs: [660,208,110],
}
const roomNightwearViews = {front: 0, left: 1, back: 2, right: 3}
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

function roomNightwearMesh(pose, view, piece, region, bounds, registerTail = true) {
  const [x,y,w,h] = bounds || roomNightwearBounds(pose,view,piece)
  const [,,,,tw,th] = region
  const columns = [0,.25,.50,.75,1]
  const dress = piece === 'dress'
  const axis = dress ? pose.hem : pose.spine
  const {rows,texture} = roomNightwearRows(pose,registerTail ? view : null,piece,axis,y,h,th)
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
    const hang = drop * (1-(1-length)*objectEase(drop/35))
    // Slide the rows over the knees in the waist plane. Keeping their order
    // in that plane prevents the broad skirt from folding over itself.
    const center = objectPoint(hip.x+across.x*shift+down.x*hang,
      hip.y+across.y*shift+down.y*hang)
    return columns.map(u=>{
      const cross = (mirror ? .5-u : u-.5)*w
      return objectPoint(center.x+across.x*cross,center.y+across.y*cross)
    })
  })
  return { vertices,rows:texture,columns:columns.map(column=>column*tw) }
}

function roomNightwearPlane(pose, region) {
  const [,,x,y,w,h] = region
  return [pose.bindPelvis.x+x,pose.bindPelvis.y+y,w,h]
}

function roomNightwearTorso(pose, view, region, neck = false) {
  const [x,y,w,h] = roomNightwearPlane(pose,region)
  const rows = roomSpineRows(pose.spine,y,h)
  const columns = [0,w*.25,w*.5,w*.75,w]
  const mirror = view === 'front' && pose.facing < 0
  const vertices = rows.map(row=>columns.map(column=>{
    const point = objectPoint(x+(mirror?w-column:column),y+row)
    const skin = roomAxisPoint(pose.spine,point,pose.rear)
    if (!neck || view==='back') return skin
    const jaw = roomHeadPoint(pose.head,point)
    const blend = objectEase((point.y-(pose.profile?137:133))/21)
    return objectBlend(jaw,skin,blend)
  }))
  return {vertices,rows,columns}
}

function paintRoomNightwearBody(ctx, fitted, pose, reflected) {
  const view = roomNightwearView(pose,reflected)
  const prefix = view==='front'?'front':view==='back'?'back':'side'
  for (const bone of ['Pelvis','Waist','Chest','Neck']) {
    const region=roomFittedNightwear[prefix+bone]
    const {vertices,rows,columns}=roomNightwearTorso(pose,view,region,bone==='Neck')
    paintRoomGrid(ctx,fitted,region,vertices,rows,columns,bone==='Neck'?.76:.42)
  }
}

function paintRoomNightwearHair(ctx, fitted, pose) {
  const region = roomFittedNightwear.frontHair
  const {vertices,rows,columns} = roomNightwearTorso(pose,'front',region)
  paintRoomGrid(ctx,fitted,region,vertices,rows,columns,.46)
}

function roomFittedSkirt(pose, view) {
  const name = view+'Skirt'
  const region = view==='back' ? roomNightwearRegion('dress',view) : roomFittedNightwear[view+'Dress']
  const bounds = view==='back' ? undefined : roomNightwearPlane(pose,region)
  return {name,region,...roomNightwearMesh(pose,view,'dress',region,bounds)}
}

function roomWornDress(pose) {
  return (pose.wardrobeLayers?.dress ?? Number(pose.outfit==='pajamas')) >= .98
}

function clipRoomLegsInDress(ctx, pose, reflected) {
  const view = roomNightwearView(pose,reflected)
  if (!roomWornDress(pose)) return
  const {name,region,rows,vertices} = roomFittedSkirt(pose,view)
  // Allow the hem and the real fabric opening to reveal the legs. Outside that
  // silhouette the thigh and shin stay under the cloth, including bent poses.
  const edges = roomFittedSkirtEdges[name]
  const projected = edges.map(([y,left,right])=>{
    const [i,j,t]=roomMeshInterval(rows,y)
    const a=objectBlend(vertices[i][0],vertices[j][0],t)
    const b=objectBlend(vertices[i].at(-1),vertices[j].at(-1),t)
    return [objectBlend(a,b,left/region[4]),objectBlend(a,b,right/region[4])]
  })
  const [a,b]=projected.at(-1)
  const across=clothAxis(a,b)
  const down=clothAxis(objectBlend(...projected[0],.5),objectBlend(a,b,.5))
  const left=objectPoint(a.x-900*across.x,a.y-900*across.y)
  const right=objectPoint(b.x+900*across.x,b.y+900*across.y)
  const floor=p=>objectPoint(p.x+900*down.x,p.y+900*down.y)
  const ring=[...projected.map(pair=>pair[0]),left,floor(left),floor(right),right,
    ...projected.map(pair=>pair[1]).reverse()]
  ctx.beginPath()
  for (const {x,y} of ring) ctx.lineTo(x,y)
  ctx.closePath()
  ctx.clip()
}

function paintRoomShirtSleeve(ctx, atlas, pose, index) {
  const arm = pose.shirtArms?.[roomRigSides[index]]
  if (!arm) return
  const {root,elbow,cuff} = roomShirtSleeveJoints(pose,pose.shirtWear,index,arm)
  paintNightwearSegment(ctx,atlas,'shirtUpperArm',roomNightwearSegment(root,elbow,roomNightArmSize.upper),1,index===1)
  paintNightwearSegment(ctx,atlas,'shirtForearm',roomNightwearSegment(elbow,cuff,roomNightArmSize.fore),1,index===1)
}

function paintRoomShirtFar(ctx, atlas, pose, alpha) {
  const wear = pose.shirtWear
  if (alpha<=0 || !wear?.visible) return
  const [sx,sy] = roomFittedNightwear.frontShirt
  ctx.save()
  ctx.globalAlpha *= alpha
  ctx.filter = 'brightness(.84)'
  if (wear.released[0]) {
    // Both layers meet on the fastening line. Behind the visible panel the
    // opposite half wraps back to its own armhole.
    const rows = shirtPlacket.map(([,y])=>y)
    const vertices = rows.map((y)=>{
      const edge = roomShirtPlacketX(y)
      const fold = edge-15-19*objectEase((y+169)/37)
      return [fold,edge].map(x=>roomShirtPanelPoint(pose,wear,0,x,y))
    })
    paintRoomGrid(ctx,atlas,[sx+17,sy+32,0,0,21,139],vertices,rows.map(y=>(y+179)*139/206),[0,21],.44)
    const backRows = [-150,-116,-73,-30,23]
    const back = backRows.map(y=>[0,1].map(index=>{
      const bind = roomNightShoulderBind(pose.profile,index)
      return roomShirtPanelPoint(pose,wear,index,bind.x-pose.bindPelvis.x,y)
    }))
    paintRoomGrid(ctx,atlas,[sx+18,sy+76,0,0,19,36],back,[0,8,18,28,36],[0,19],.46)
  }
  paintRoomShirtSleeve(ctx,atlas,pose,0)
  ctx.restore()
}

function paintRoomWardrobeShirt(ctx, atlas, pose, view) {
  const region = roomFittedNightwear[pose.profile?'sideShirt':'frontShirt']
  const wear = pose.shirtWear
  if (wear?.visible) {
    paintRoomShirtFar(ctx,atlas,pose,objectEase((wear.gather-.43)/.54))
    const [,,x,y,w,h] = region
    const shoulder = roomNightShoulderBind(pose.profile,1)
    const rows = [...new Set([...roomSpineRows(pose.spine,pose.bindPelvis.y+y,h),
      shoulder.y-pose.bindPelvis.y-y,
      ...shirtFastenings.map(([,height])=>height-y)])].sort((a,b)=>a-b)
    const columns = [0,w*.25,w*.50,w*.75,w,shoulder.x-pose.bindPelvis.x-x].sort((a,b)=>a-b)
    const vertices = rows.map(v=>columns.map(u=>roomShirtPanelPoint(pose,wear,1,x+u,y+v)))
    paintRoomGrid(ctx,atlas,region,vertices,rows,columns,.49)
    const [sx,sy,tx,ty] = roomFittedNightwear.frontShirt
    for (const [i,[px,py]] of shirtFastenings.slice(1).entries()) {
      const at = roomShirtPanelPoint(pose,wear,1,px,py)
      ctx.save()
      ctx.beginPath()
      ctx.ellipse(at.x,at.y,2,2.4,0,0,Math.PI*2)
      ctx.clip()
      ctx.drawImage(atlas,sx+9+(i===3?1:0)-tx-2,sy+py-ty-3,5,5,at.x-2,at.y-2.4,4,4.8)
      ctx.restore()
    }
    paintRoomShirtSleeve(ctx,atlas,pose,1)
    return
  }
  const {vertices,rows,columns} = roomNightwearTorso(pose,view,region)
  paintRoomGrid(ctx,atlas,region,vertices,rows,columns,.52)
}

function paintRoomNightwear(ctx, atlas, fitted, pose, reflected) {
  const view = roomNightwearView(pose,reflected)
  const layers = pose.wardrobeLayers
  const dress = layers?.dress ?? Number(pose.outfit==='pajamas')
  const worn = roomWornDress(pose)
  if (fitted && view !== 'back') {
    const prefix = pose.profile?'side':'front'
    const plane = roomFittedNightwear[prefix+'Briefs']
    const {vertices,rows,columns} = roomNightwearTorso(pose,view,plane)
    const paint = piece => paintRoomGrid(ctx,fitted,roomFittedNightwear[piece],vertices,rows,columns,.42)
    paint(prefix+'Briefs')
    if (worn) {
      const skirt = roomFittedSkirt(pose,view)
      paintRoomGrid(ctx,fitted,skirt.region,skirt.vertices,skirt.rows,skirt.columns,.5)
    } else if ((layers?.shirt ?? 0)<.995 || pose.shirtWear?.released.some(value=>value>0)) paint(prefix+'Bra')
    if (layers?.shirt > 0 || pose.shirtWear?.visible) paintRoomWardrobeShirt(ctx,fitted,pose,view)
    if (!pose.profile) paint('frontFringe')
    if (worn || !dress) return
  } else {
    if (!fitted) paintNightwearSkin(ctx,pose)
    const pieces = worn ? ['briefs'] : ['briefs','bra']
    for (const piece of pieces) {
      const region=roomNightwearRegion(piece,view)
      const {vertices,rows,columns}=roomNightwearMesh(pose,view,piece,region)
      paintRoomGrid(ctx,atlas,region,vertices,rows,columns,.5)
    }
    if (fitted && layers?.shirt > 0) paintRoomWardrobeShirt(ctx,fitted,pose,view)
  }
  if (dress > 0) {
    const loose = fitted && !worn
    const region = loose ? roomFittedNightwear.looseDress : roomNightwearRegion('dress',view)
    const {vertices,rows,columns} = roomNightwearMesh(pose,view,'dress',region)
    ctx.save()
    if (!worn) ctx.translate(14*(1-dress),-147*(1-dress))
    paintRoomGrid(ctx,loose?fitted:atlas,region,vertices,rows,columns,.56)
    ctx.restore()
  }
}
