`timescale 1ns/1ps
`default_nettype none
// The world multiplexer sees the live port. The policy sees only its committed observation.
module learn(input wire clk,rst,start,input wire [7:0] flags,input wire [255:0] world,input wire [31:0] randoms,input wire flicker,input wire [6:0] index,output reg done,output reg [47:0] result);
localparam IDLE=0,CLR=1,PORT=2,WIN=3,INIT=4,FETCH=5,ROM=6,PROB=7,PRED=8,PAIR=9,NEXT=10,PLAN=11,DRIVE=12,COMP=13,EXEC=14,OBS=15,ERR=16,GAIN=17,GET=18,UP=19,ENDSTEP=20,PREP=21,SELECT=22;
reg [4:0] st;
reg [44:0] mem[0:95]; // 5-bit count followed by eight 5-bit marginal counts
reg [255:0] pairs[0:2]; // (i,j,value_i,value_j) seen
reg signed [7:0] gain[0:2];reg [3:0] visits[0:2];reg [1:0] cool[0:2],tries[0:2];
reg [7:0] masks[0:2],bits[0:2];reg [15:0] used[0:2],covered[0:2];
// CX3: station 3 is reserved for a read (18) or atomic write (98).
// The existing UART only issues a complete CRC-checked page. Never send a
// control page through PORT, EXEC or CLR. Writes use a compare-and-set revision.
localparam [31:0] MAGIC=32'h31474643; // CFG1, little endian
reg [31:0] settings,life_steps;
reg [15:0] revision,births;
wire control=flags[4:3]==3;
wire header_ok=world[31:0]==MAGIC && world[255:80]==0;
wire rd_ok=header_ok && flags==8'h18 && world[79:32]==0;
wire wr_ok=header_ok && flags==8'h98 && world[79:64]==revision && revision!=16'hffff &&
           world[39:32]<=2 && world[47:40]>=1 && world[47:40]<=8 &&
           world[55:48]>=1 && world[55:48]<=3 && world[63:56]<=3;
wire [1:0] gain_mode=settings[1:0],max_tries=settings[17:16],wait_visits=settings[25:24];
wire [3:0] min_cert=settings[11:8];
wire [1:0] read_port=index[1:0]-2'd3;
reg [3:0] tape[0:255];reg [1:0] last,id,slot,champ;reg [7:0] fastest,altfast;
reg [6:0] clearptr;reg [1:0] r;reg [3:0] m,stepno,motor,alt;
reg [2:0] i,j;reg [7:0] mask,want,y;reg [1:0] attempt;
reg [15:0] avoid;reg [3:0] top;reg explore;
reg [44:0] rows[0:3];reg [39:0] estimates[0:15];reg [39:0] pr,prior;
reg [7:0] variable_bits;reg [255:0] history;reg [4:0] drive,adr;
reg [5:0] cur,altcur;wire [7:0] latency,altlat;
hh_latency h(.drive(cur),.latency(latency));hh_latency h2(.drive(altcur),.latency(altlat));
wire [1:0] portid=randoms[slot*2+:2];wire [2:0] jitter=randoms[11+slot*3+:3];
wire [3:0] offset=randoms[23:20];wire [3:0] draw=randoms[27:24];
function [5:0] limit; input integer x; begin if(x<3)limit=3;else if(x>40)limit=40;else limit=x[5:0];end endfunction
// Explicit sign-magnitude shift: JS Math.trunc(-2/8) is zero, not -1.
function integer trunc8;input integer x;reg [31:0] mag;begin mag=x[31]?(~x+32'd1):x;trunc8=x[31]?-(mag>>3):(mag>>3);end endfunction
function [5:0] current;
 input reg signed [7:0] g;input reg [2:0] u;input reg active,fresh,repeatid;
 input reg [1:0] mode;integer v;
 begin
  v=trunc8({{24{g[7]}},g});
  if(mode==0)v=0;else if(mode==2)v=v+v;
  v=v+12+u;if(active)v=v+9;if(fresh)v=v+4;if(repeatid)v=v-2;
  current=limit(v);
 end
endfunction
function [4:0] loc;input reg [1:0] k;input reg [3:0] a;begin case(k)0:loc={1'b0,a};1:loc={3'b100,a[3:2]};2:loc={3'b101,a[1:0]};default:loc=24;endcase end endfunction
wire [4:0] pp[0:3];reg [4:0] pv[0:3];reg [4:0] wn[0:3],nn[0:3];
genvar u,v;
generate for(u=0;u<4;u=u+1)begin: probs
 prob p(.w(wn[u]),.n(nn[u]),.y(pp[u]));
end endgenerate
wire [5:0] ab={1'b0,pv[1]}+pv[2];
wire [4:0] estimate=nn[0]!=0 ? pv[0] : (nn[1]==0&&nn[2]==0) ? 5'd8 : ab<pv[3] ? 5'd0 : ab>pv[3]+6'd16 ? 5'd16 : ab-pv[3];
wire [4:0] xi=pr[5*i+:5],xj=pr[5*j+:5];
wire [3:0] ci=xi<8 ? 8-xi : xi-8,cj=xj<8 ? 8-xj : xj-8;
wire [3:0] certainty=ci<cj?ci:cj;
wire [7:0] pattern=(8'b1<<i)|(8'b1<<j);
wire [7:0] desired=((xi>=8)?(8'b1<<i):0)|((xj>=8)?(8'b1<<j):0);
wire [7:0] pairkey={i,j,(xi>=8),(xj>=8)};
wire [255:0] thispair;
generate for(u=0;u<8;u=u+1)begin: front
 for(v=0;v<8;v=v+1)begin: back
 assign thispair[32*u+4*v+:4]=4'b0001<<{y[u],y[v]};
 end
end endgenerate
reg [2:0] low,high;reg [39:0] pred;
function [2:0] lsb;input reg [7:0] b;integer t;begin lsb=0;for(t=7;t>=0;t=t-1)if(b[t])lsb=t;end endfunction
function [2:0] msb;input reg [7:0] b;integer t;begin msb=0;for(t=0;t<8;t=t+1)if(b[t])msb=t;end endfunction
wire [4:0] p0=pred[5*low+:5],p1=pred[5*high+:5];
wire [4:0] s0=want[low]?p0:16-p0,s1=want[high]?p1:16-p1;
wire [3:0] envmotor=(id!=flags[4:3])?randoms[31:28]:flags[5]?tape[{flags[7],index}]:motor;
reg [4:0] envaddr;
reg signed [12:0] advantage;
wire [4:0] priorerr=y[i]?16-prior[5*i+:5]:prior[5*i+:5];
wire [4:0] actualerr=y[i]?16-pred[5*i+:5]:pred[5*i+:5];
wire [9:0] oldsq=priorerr*priorerr,newsq=actualerr*actualerr;
function signed [7:0] adapt;input reg signed [7:0] old;input reg signed [12:0] a;integer val;begin val={{24{old[7]}},old};val=trunc8(7*val+trunc8({{19{a[12]}},a}));if(val>64)adapt=64;else if(val< -48)adapt= -48;else adapt=val[7:0];end endfunction
reg [44:0] oldrow;wire [44:0] newrow;
assign newrow[4:0]=oldrow[4:0]==31 ? 5'd16 : oldrow[4:0]+1'b1;
generate for(u=0;u<8;u=u+1)begin:learnbit
 wire [4:0] oldw=oldrow[5+u*5+:5];
 assign newrow[5+u*5+:5]=(oldrow[4:0]==31?{1'b0,oldw[4:1]}:oldw)+y[u];
end endgenerate
integer k;
always @(posedge clk)begin
 done<=0;
 if(rst)begin
   st<=IDLE;last<=3;settings<=32'h03030201;revision<=0;life_steps<=0;births<=0;
 end else case(st)
 IDLE:if(start && control)begin
   done<=1;
   case(index)
    0:begin
      if(wr_ok)begin settings<=world[63:32];revision<=revision+1'b1;end
      result<={7'd0,(wr_ok||rd_ok),flags,MAGIC};
    end
    1:result<={revision,settings};
    2:result<={births,life_steps};
    3,4,5:result<=births==0 ? 48'd0 : {bits[read_port],masks[read_port],covered[read_port],4'b0,visits[read_port],gain[read_port]};
    default:result<=0;
   endcase
 end else if(start)begin
   slot<=randoms[9:8];fastest<=255;r<=0;clearptr<=0;
   if(flags[0]&&index==0)begin
     st<=CLR;last<=3;births<=births+1'b1;life_steps<=0;
   end else st<=PORT;
 end
 CLR:begin
   mem[clearptr]<=0;
   for(k=0;k<3;k=k+1)begin pairs[k]<=0;gain[k]<=0;visits[k]<=0;cool[k]<=0;tries[k]<=0;masks[k]<=0;bits[k]<=0;used[k]<=0;covered[k]<=0;end
   if(clearptr==95)st<=PORT;else clearptr<=clearptr+1'b1;
 end
 PORT:begin
   cur<=current(flags[1]?8'sd0:gain[portid],jitter,masks[portid]!=0,visits[portid]<8,last==portid,gain_mode);st<=WIN;
 end
 WIN:begin
   if(latency<fastest)begin fastest<=latency;champ<=portid;end
   slot<=slot==2?0:slot+1'b1;r<=r+1'b1;st<=r==2?SELECT:PORT;
 end
 SELECT:begin id<=randoms[10]?randoms[randoms[7:6]*2+:2]:champ;st<=INIT;end
 INIT:begin
   top<=min_cert-1'b1;stepno<=0;r<=0;alt<=0;history<=pairs[id];
   mask<=masks[id];want<=bits[id];attempt<=tries[id];avoid<=used[id];
   if(masks[id]!=0||(!flags[2]&&visits[id]>=4&&cool[id]==0&&covered[id]!=16'hffff))begin explore<=1;m<=offset;end
   else begin explore<=0;m<=draw;motor<=draw;end
   st<=FETCH;
 end
 FETCH:begin
   rows[r]<=mem[{id,loc(r,m)}];r<=r+1'b1;if(r==3)begin i<=0;st<=ROM;end
 end
 ROM:begin
   for(k=0;k<4;k=k+1)begin wn[k]<=rows[k][5+5*i+:5];nn[k]<=rows[k][4:0];end
   st<=PROB;
 end
 PROB:begin for(k=0;k<4;k=k+1)pv[k]<=pp[k];st<=PRED;end
 PRED:begin
   variable_bits[i]<=wn[3]!=0&&wn[3]!=nn[3];prior[5*i+:5]<=pv[3];pr[5*i+:5]<=estimate;
   i<=i+1'b1;if(i==7)begin j<=1;st<=explore&&masks[id]==0?PAIR:NEXT;end else st<=ROM;
 end
 PAIR:begin
   if(variable_bits[i]&&variable_bits[j]&&certainty>top&&!history[pairkey])begin top<=certainty;mask<=pattern;want<=desired;end
   if(j<7)j<=j+1'b1;else if(i<6)begin i<=i+1'b1;j<=i+2;end else st<=NEXT;
 end
 NEXT:begin
   estimates[m]<=pr;
   if(!explore||stepno==15)begin stepno<=0;m<=offset;fastest<=255;altfast<=255;low<=lsb(mask);high<=msb(mask);st<=PLAN;end
   else begin stepno<=stepno+1'b1;m<=m+1'b1;st<=FETCH;end
 end
 PLAN:begin
   if(mask==0)begin motor<=draw;st<=EXEC;end else begin pred<=estimates[m];st<=DRIVE;end
 end
 DRIVE:begin
   cur<=limit(5+s0+s1-(avoid[m]?8:0));altcur<=limit(21-s0+s1);st<=COMP;
 end
 COMP:begin
   if(latency<fastest)begin fastest<=latency;motor<=m;end
   if(attempt==0&&altlat<altfast)begin altfast<=altlat;alt<=m;end
   m<=m+1'b1;stepno<=stepno+1'b1;st<=stepno==15?EXEC:PLAN;
 end
 EXEC:begin
   pred<=estimates[motor];if(flags[6])tape[{flags[7],index}]<=motor;
   envaddr<={envmotor,flicker};st<=OBS;
 end
 OBS:begin y<=world[envaddr*8+:8];advantage<=0;i<=0;st<=ERR;end
 ERR:begin
   advantage<=advantage+$signed({3'b0,oldsq})-$signed({3'b0,newsq});i<=i+1'b1;if(i==7)st<=GAIN;
 end
 GAIN:begin
   if(mask==0)gain[id]<=adapt(gain[id],advantage);
   pairs[id]<=history|thispair;covered[id]<=covered[id]|(16'd1<<motor);last<=id;
   if(visits[id]<8)visits[id]<=visits[id]+1'b1;
   if(cool[id]!=0)cool[id]<=cool[id]-1'b1;
   if(mask!=0)begin
     // A new limit applies at the next outcome, not retroactively to a pending action.
     if((y&mask)==want||attempt>=max_tries-1'b1)begin masks[id]<=0;bits[id]<=0;tries[id]<=0;used[id]<=0;cool[id]<=wait_visits;end
     else begin masks[id]<=mask;bits[id]<=want;tries[id]<=attempt+1'b1;used[id]<=avoid|(16'b1<<motor);end
   end
   r<=0;st<=GET;
 end
 GET:begin adr<=loc(r,motor);oldrow<=mem[{id,loc(r,motor)}];st<=UP;end
 UP:begin mem[{id,adr}]<=newrow;r<=r+1'b1;st<=r==3?ENDSTEP:GET;end
 ENDSTEP:begin life_steps<=life_steps+1'b1;result<={4'b0,alt,(gain[id]+8'd48),want,mask,y,(mask==0?2'd0:attempt+1'b1),motor,id};done<=1;st<=IDLE;end
 default:st<=IDLE;
 endcase
end
endmodule
`default_nettype wire
