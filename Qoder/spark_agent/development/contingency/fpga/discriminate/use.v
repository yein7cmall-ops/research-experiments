`timescale 1ns/1ps
`default_nettype none
// Fixed three-way first-spike competition. The policy is not wired to the
// device map, connected port, or condition. Only the transducer reads them.
module use_test(input wire clk,rst,start,input wire [6:0] index,input wire [255:0] world,input wire [31:0] x,output reg done,output reg [47:0] result);
 localparam IDLE=0,RACE=1,ACT=2,TRANS=3,LEARN=4,REPORT=5;
 reg [2:0] st;
 reg [47:0] known[0:1];reg [95:0] moves[0:1];
 reg signed [5:0] value[0:2];reg [1:0] outlet[0:2];reg [2:0] exposures[0:2];
 reg [3:0] pulse[0:2];reg [1:0] port,last,action,truth,goal,effect;
 reg [1:0] previous;reg opened,wasKnown,observed;reg [1:0] sample;
 reg saved[0:127];
 wire [7:0] mode=world[7:0];
 wire training=index<32 && !mode[7];wire test=index>=32 && index<48;
 wire first=!mode[7]&&index==0;
 wire [1:0] teachingPort=world[9:8];
 wire [1:0] connected=world[11:10]; // 3 = outlet mechanically intact but empty
 wire [1:0] blocked=world[13:12];
 wire [1:0] resource=world[15:14];
 wire [3:0] glyph=x[3:0];wire [3:0] sampleGlyph=x[7:4];
 wire [1:0] draw=x[9:8];wire [1:0] tie=x[11:10];
 wire [1:0] best;wire [5:0] cur[0:2];wire [7:0] lat[0:2];
 function [5:0] drive;
  input reg [2:0] noise;input reg signed [5:0] learned;input reg [3:0] old;
  input reg learning,repeatPort,commit;
  integer v;begin v=learned;if(learning)v=old;v=v+12+noise;if(repeatPort)v=v-2;if(commit)v=v+2;
    if(v<3)drive=3;else if(v>40)drive=40;else drive=v[5:0];end
 endfunction
 function [1:0] winner;
  input reg [7:0] a,b,c;input reg [1:0] t;
  begin case(t)
    0:winner=a<=b&&a<=c ? 0 : b<=c ? 1 : 2;
    1:winner=b<=c&&b<=a ? 1 : c<=a ? 2 : 0;
    default:winner=c<=a&&c<=b ? 2 : a<=b ? 0 : 1;
   endcase end
 endfunction
 genvar j;
 generate for(j=0;j<3;j=j+1)begin: choice
  assign cur[j]=drive(x[12+3*j+:3],value[j],pulse[j],training,last==j,goal!=0&&outlet[j]==goal);
  hh_latency h(.drive(cur[j]),.latency(lat[j]));
 end endgenerate
 assign best=winner(lat[0],lat[1],lat[2],tie);
 wire [5:0] key={port,glyph};wire [5:0] skey={port,sampleGlyph};
 wire present=known[mode[7]][key];
 wire [1:0] retrieved=moves[mode[7]][2*key+:2];
 wire correct=action==truth;
 wire earned=!training&&!test&&correct&&port==connected;
 wire pay=mode[3]?saved[index]:earned;
 wire positive=mode[1]?opened:observed;
 function signed [5:0] update;
  input reg signed [5:0] old;input reg success;integer z;begin
   z=old;if(z<0)z=-((-z*3)>>2);else z=(z*3)>>2;
   if(success)z=z+4;else z=z-2;
   if(z>10)update=10;else if(z< -7)update= -7;else update=z[5:0];end
 endfunction
 integer k;
 always @(posedge clk)begin
  done<=0;
  if(rst)st<=IDLE;
  else case(st)
   IDLE:if(start)begin
    // Maintain the two learned symbol banks across the change of use. Reset
    // only the choice traces and effect intentions at the change of context.
    if(index==0)begin
     if(!mode[7])begin known[0]<=0;known[1]<=0;moves[0]<=0;moves[1]<=0;end
     for(k=0;k<3;k=k+1)begin
      pulse[k]<=(mode[0]&&teachingPort==k)?5:0;
      value[k]<=0;outlet[k]<=0;exposures[k]<=0;
     end
     last<=3;previous<=3;
    end
    // A bounded repeat-intention, NOT a claim of spontaneous novel goals.
    // Only an effect encountered twice can be chosen; propose before action.
    goal<=0;
    if(!training&&!test&&index!=0&&!mode[2]&&last<3)
     if(exposures[last]>=2&&value[last]>0)goal<=outlet[last];
    st<=RACE;
   end
   RACE:begin
    if(first||test)port<=teachingPort;else port<=best;
    previous<=last;st<=ACT;
   end
   ACT:begin
    wasKnown<=present;action<=(present&&(training||test||port!=blocked))?retrieved:draw;
    truth<=world[16+2*key+:2];sample<=world[112+2*skey+:2];st<=TRANS;
   end
   TRANS:begin
    opened<=correct;observed<=pay;effect<=pay?resource:0;
    if(mode[4])saved[index]<=earned;
    st<=LEARN;
   end
   LEARN:begin
    if(training)begin known[0][key]<=1;moves[0][2*key+:2]<=truth;end
    else if(!test)begin
     value[port]<=update(value[port],positive);last<=port;
     if(observed)begin
      outlet[port]<=effect;if(exposures[port]<7)exposures[port]<=exposures[port]+1'b1;
     end
     if(!mode[7]&&opened&&port==connected&&!mode[5])begin known[1][skey]<=1;moves[1][2*skey+:2]<=sample;end
    end
    st<=REPORT;
   end
   REPORT:begin
    result<={8'hc1,2'b0,value[port],4'b0,sampleGlyph,4'b0,glyph,previous,wasKnown,observed,opened,(goal!=0&&goal==effect),goal,truth,effect,action,port};
    done<=1;st<=IDLE;
   end
   default:st<=IDLE;
  endcase
 end
endmodule
`default_nettype wire
