`timescale 1ns/1ps
`default_nettype none
module twin_b #(parameter integer CPB=434,QUARTER=125,WAIT_CYCLES=600000)(input wire clk, input wire reset_n,input wire uart_rx, output wire uart_tx,inout wire iic_scl,iic_sda);
 reg [2:0] sync;
 always @(posedge clk or negedge reset_n) if(!reset_n) sync<=7;else sync<={sync[1:0],1'b0};
 reg [7:0] por;
 always @(posedge clk)if(sync[2])por<=0;else if(!(&por))por<=por+1'b1;
 wire rst=sync[2]||!(&por);
 reg [1:0] rx; reg [15:0] tick;reg [3:0] bitno;reg [7:0] data;reg valid;
 always @(posedge clk) begin
  rx<={rx[0],uart_rx};valid<=0;
  if(rst)begin bitno<=0;tick<=0;data<=0;rx<=3;end
  else if(bitno==0)begin if(!rx[1])begin tick<=CPB/2-1;bitno<=1;end end
  else if(tick!=0)tick<=tick-1'b1;
  else begin
   tick<=CPB-1;
   if(bitno==1)bitno<=rx[1]?0:2;
   else if(bitno==10)begin valid<=rx[1];bitno<=0;end
   else begin data<={rx[1],data[7:1]};bitno<=bitno+1'b1;end
  end
 end
 // TWP2 opcodes 0/1 sense, 2/3 learn with verified commit, 5 dump, 6 status,
 // 7 cold reread, 8 seed into empty RAM only, 9 initial commit, 10 discard incomplete seed.
 reg [2:0] pos;reg [7:0] op,seqno,check;reg [15:0] flags;reg [17:0] timeout;
 reg [4:0] stage;wire busy;reg launch;wire [127:0] times;
 wire [1023:0] synapses,saved;
 wire ready,has,failed,locked,active,restore;wire [1:0] blank,good;wire [31:0] gen;
 wire learn=op==2||op==3;
 wire seed=op==8&&!has&&blank==3;
 wire permitted=!failed&&!locked&&((has&&learn)||(!has&&blank==3&&op==9&&flags==16'hb29a));
 wire save=(stage==2)&&permitted;
 wire reload=stage==1&&op==7&&flags==16'hb207;
 store #(.QUARTER(QUARTER),.WAIT_CYCLES(WAIT_CYCLES)) nv(.clk(clk),.rst(rst),.save(save),.reload(reload),.current(synapses),.restored(saved),.restore(restore),.ready(ready),.valid(has),.failed(failed),.locked(locked),.generation(gen),.active(active),.blank(blank),.good(good),.scl(iic_scl),.sda(iic_sda));
 wire [127:0] info={80'b0,4'b0,good,blank,4'b0,active,locked,failed,has,gen};
 wire [127:0] body=(op==6||op==7||op==9||op==10) ? info : op==5 ? synapses[flags[2:0]*128+:128] : times;
 wire error=failed||((learn||op==9)&&!permitted&&op!=9)||(op==9&&!has)||(op==8&&!seed);
 wire [191:0] payload={body,flags,seqno,op,(error ? 32'h21525245 : 32'h32505754)};
 trace_uart #(.CLKS_PER_BIT(CPB)) tx(.clk(clk),.rst(rst),.start(launch),.payload(payload),.busy(busy),.tx(uart_tx));
 always @(posedge clk) begin
  launch<=0;
  if(rst)begin stage<=0;pos<=0;op<=0;flags<=0;seqno<=0;timeout<=0;check<=0;end
  else if(stage!=0)begin
   if(stage==18)begin if(ready)begin launch<=1;stage<=0;end end else stage<=stage+1'b1;
  end else if(valid&&!busy&&!launch&&ready)begin
   timeout<=0;check<=check^data;
   case(pos)
    0:begin pos<=(data==8'hd7) ? 1 : 0;check<=data;end
    1:pos<=(data==8'h3c) ? 2 : 0;
    2:begin op<=data;pos<=3;end
    3:begin seqno<=data;pos<=4;end
    4:begin flags[7:0]<=data;pos<=5;end
    5:begin flags[15:8]<=data;pos<=6;end
    default:begin pos<=0;if(data==check&&op<=10&&op!=4)stage<=1;end
   endcase
  end else if(pos!=0)begin if(timeout==18'h3ffff)pos<=0;else timeout<=timeout+1'b1;end
 end
 wire [3:0] src=stage[3:0]-4'd2;
 genvar i,k;
 generate for(i=0;i<16;i=i+1) begin: cellbank
  wire [3:0] syn [0:15];
  for(k=0;k<16;k=k+1)begin: link
   assign synapses[(i*16+k)*4+:4]=syn[k];
   if(i==k)begin assign syn[k]=0;end
   else begin
    reg [3:0] weight;
    always @(posedge clk)begin
     if(rst||reload||(stage==1&&op==10&&flags==16'hb20a&&!has))weight<=0;
     else if(restore)weight<=saved[(i*16+k)*4+:4];
     else if(stage==1&&!failed&&!locked&&(seed||(has&&learn))&&flags[i]&&flags[k])begin
      if((op==2||seed)&&weight!=15)weight<=weight+1'b1;
      if(op==3&&weight!=0)weight<=weight-1'b1;
     end
    end
    assign syn[k]=weight;
   end
  end
  reg [5:0] drive;
  wire [6:0] next_drive={1'b0,drive}+{3'b0,syn[src]};
  always @(posedge clk)begin
   if(rst)drive<=6'd8;
   else if(stage==1)drive<=flags[i]?6'd21:6'd8;
   else if(stage>=2&&stage<=17&&flags[src]) drive<=next_drive>40?6'd40:next_drive[5:0];
  end
  hh_latency hh(.drive(drive),.latency(times[i*8+:8]));
 end endgenerate
endmodule
`default_nettype wire
